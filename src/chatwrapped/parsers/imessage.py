"""iMessage parser for the Messages database on macOS (``chat.db``).

The database is opened read-only. macOS only lets a terminal read it after
the terminal app has been given Full Disk Access, so the most common failure
here gets a plain-English explanation of how to turn that on.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from ..model import MEDIA, SYSTEM, TEXT, Chat, ChatWrappedError, Message

_APPLE_EPOCH = 978307200  # 2001-01-01 in Unix seconds

FULL_DISK_ACCESS_HELP = (
    "macOS is blocking access to your Messages database.\n"
    "To allow it:\n"
    "  1. Open System Settings > Privacy & Security > Full Disk Access.\n"
    "  2. Turn on the switch for the terminal app you are using (Terminal, iTerm, ...).\n"
    "  3. Quit and reopen the terminal, then run the command again.\n"
    "chatwrapped only reads the database. It never changes or uploads it."
)


def default_db_path() -> Path:
    return Path.home() / "Library" / "Messages" / "chat.db"


def text_from_attributed_body(blob: bytes | None) -> str:
    """Pull the plain text out of the binary ``attributedBody`` column.

    Newer macOS versions leave ``message.text`` empty and store the text in a
    serialized NSAttributedString. The string follows an "NSString" marker as
    a length-prefixed UTF-8 run.
    """
    if not blob:
        return ""
    start = blob.find(b"NSString")
    if start < 0:
        return ""
    plus = blob.find(b"+", start + 8, start + 20)
    if plus < 0:
        return ""
    pos = plus + 1
    if pos >= len(blob):
        return ""
    length = blob[pos]
    pos += 1
    if length == 0x81:
        length = int.from_bytes(blob[pos : pos + 2], "little")
        pos += 2
    elif length == 0x82:
        length = int.from_bytes(blob[pos : pos + 4], "little")
        pos += 4
    return blob[pos : pos + length].decode("utf-8", errors="replace")


def _to_datetime(value: int, tz=None) -> datetime:
    seconds = value / 1_000_000_000 if abs(value) > 10**11 else value
    return datetime.fromtimestamp(seconds + _APPLE_EPOCH, tz).replace(tzinfo=None)


def _is_protected(path: Path) -> bool:
    """True when the file itself can't be read, which is what macOS privacy protection looks like."""
    try:
        with open(path, "rb") as handle:
            handle.read(16)
    except OSError:
        return True
    return False


class IMessageParser:
    name = "imessage"

    def sniff(self, path: Path) -> bool:
        if path.is_dir() or path.suffix.lower() != ".db":
            return False
        try:
            with open(path, "rb") as f:
                return f.read(15) == b"SQLite format 3"
        except OSError:
            return path.name == "chat.db"

    def parse(self, path: Path, chat: str | None = None, tz=None, **_ignored) -> Chat:
        if not path.exists():
            raise ChatWrappedError(
                f"I can't find a Messages database at '{path}'.\n"
                "iMessage support only works on a Mac that is signed in to Messages."
            )
        try:
            con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
            con.execute("SELECT 1 FROM message LIMIT 1").fetchall()
        except (sqlite3.Error, PermissionError) as exc:
            reason = str(exc).lower()
            if "no such table" in reason:
                raise ChatWrappedError(
                    f"'{path.name}' is a database, but not a Messages chat.db."
                ) from None
            if "not a database" in reason or "malformed" in reason or "encrypted" in reason or "corrupt" in reason:
                raise ChatWrappedError(
                    f"'{path.name}' is damaged or isn't a Messages database, so I can't read it."
                ) from None
            if not _is_protected(path):  # readable, so this is not a macOS privacy block
                raise ChatWrappedError(
                    f"I couldn't open '{path.name}' as a Messages database. The file may be damaged."
                ) from None
            raise ChatWrappedError(FULL_DISK_ACCESS_HELP) from None

        try:
            chats = con.execute(
                "SELECT c.ROWID, c.chat_identifier, COALESCE(c.display_name, ''), COUNT(j.message_id) "
                "FROM chat c JOIN chat_message_join j ON j.chat_id = c.ROWID "
                "GROUP BY c.ROWID ORDER BY COUNT(j.message_id) DESC"
            ).fetchall()
            if not chats:
                raise ChatWrappedError("Your Messages database has no conversations in it.")
            note = None
            if chat:
                needle = chat.lower()
                hits = [c for c in chats if needle in str(c[1]).lower() or needle in str(c[2]).lower()]
                if not hits:
                    raise ChatWrappedError(
                        f"No iMessage conversation matches '{chat}'. Try part of the phone "
                        "number, email address or group name."
                    )
                picked = hits[0]
            else:
                picked = chats[0]
                if len(chats) > 1:
                    note = (
                        f"Found {len(chats)} conversations. I picked the biggest one. "
                        'Add --chat "name or number" to pick another.'
                    )
            rows = con.execute(
                "SELECT m.date, m.is_from_me, m.text, m.attributedBody, h.id, "
                "m.cache_has_attachments, m.associated_message_type "
                "FROM message m JOIN chat_message_join j ON j.message_id = m.ROWID "
                "LEFT JOIN handle h ON h.ROWID = m.handle_id "
                "WHERE j.chat_id = ? ORDER BY m.date",
                (picked[0],),
            ).fetchall()
        except (sqlite3.Error, TypeError, ValueError, AttributeError):
            raise ChatWrappedError(
                "I could open your Messages database but couldn't read it. "
                "This macOS version may store messages in a layout I don't know yet."
            ) from None
        finally:
            con.close()

        result = Chat(title=str(picked[2] or picked[1] or "iMessage chat"), source="imessage")
        if note:
            result.notes.append(note)
        for date, from_me, text, body, handle, has_attachment, assoc in rows:
            # a damaged or tampered database can hold any type in any column
            try:
                ts = _to_datetime(date if isinstance(date, (int, float)) else 0, tz)
            except (ValueError, OverflowError, OSError):
                continue
            sender = "You" if from_me else (handle if isinstance(handle, str) and handle else "Unknown")
            if not isinstance(text, str) or not text:
                text = text_from_attributed_body(body if isinstance(body, bytes) else None)
            text = text.replace("\ufffc", "").strip()[:100_000]
            if isinstance(assoc, int) and 2000 <= assoc < 4000:  # tapbacks: "Loved ...", "Laughed at ..."
                result.messages.append(Message(ts, None, text, SYSTEM))
            elif text:
                result.messages.append(Message(ts, sender, text, TEXT))
            elif has_attachment:
                result.messages.append(Message(ts, sender, "", MEDIA))
        if any(m.sender and m.sender.startswith("+") for m in result.messages):
            result.notes.append(
                "iMessage knows phone numbers, not contact names, and the cards mask them. "
                "Use --rename \"+15551234=Sam\" to give someone a name."
            )
        return result


PARSER = IMessageParser()
