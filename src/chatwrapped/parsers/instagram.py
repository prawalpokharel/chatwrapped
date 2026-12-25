"""Instagram "Download your information" parser (JSON format).

Accepts the whole export .zip, the unzipped export folder, one conversation
folder, or a single ``message_1.json`` file.

Instagram writes its JSON with every UTF-8 byte stored as a separate Latin-1
character, so "é" arrives as "Ã©" and emoji arrive as four junk letters.
``fix_text`` reverses that.
"""

from __future__ import annotations

import json
import re
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from ..limits import MAX_LINE_BYTES, MAX_TOTAL_BYTES, check_size, read_limited, too_big
from ..model import MEDIA, SYSTEM, TEXT, Chat, ChatWrappedError, Message

_MESSAGE_FILE = re.compile(r"(?:^|/)message_\d+\.json$")
_SYSTEM = re.compile(
    r"^(?:.{0,80} )?(?:liked a message|reacted .{1,12} to (?:your|a) message"
    r"|started a (?:video|audio) (?:chat|call)|missed (?:a |your )?(?:video|audio) (?:chat|call)"
    r"|named the group .*|changed the group photo|changed the theme.*|set the nickname.*"
    r"|set (?:your|their|his|her) nickname.*|added .{1,80} to the group|left the group"
    r"|(?:video|audio) (?:chat|call) ended|unsent a message|created the group.*)\.?$",
    re.I | re.S,
)
_ATTACHMENT = re.compile(r"^(?:.{0,80} )?sent an attachment\.?$|^.{0,80} shared a (?:story|reel|post)\.?$", re.I)
_MEDIA_KEYS = ("photos", "videos", "audio_files", "gifs", "sticker", "share", "files")


def fix_text(value: str) -> str:
    """Undo Instagram's Latin-1-encoded UTF-8. Leaves already-correct text alone."""
    try:
        return value.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return value


def parse_documents(docs: list[dict], tz=None) -> Chat:
    """Build a chat from one or more ``message_N.json`` documents of one thread."""
    title = "Instagram chat"
    chat = Chat(title=title, source="instagram")
    for doc in docs:
        if not isinstance(doc, dict) or "messages" not in doc:
            continue
        if doc.get("title"):
            chat.title = fix_text(str(doc["title"]))
        if not isinstance(doc["messages"], list):
            continue
        for raw in doc["messages"]:
            if not isinstance(raw, dict):
                continue
            ms = raw.get("timestamp_ms")
            sender = raw.get("sender_name")
            content = raw.get("content")
            if not isinstance(ms, (int, float)) or not isinstance(sender, str) or not sender:
                continue
            try:
                ts = datetime.fromtimestamp(ms / 1000, tz).replace(tzinfo=None)
            except (ValueError, OverflowError, OSError):
                continue
            sender = fix_text(sender)[:200]
            text = fix_text(content[:MAX_LINE_BYTES] if isinstance(content, str) else "").strip()
            has_media = any(raw.get(k) for k in _MEDIA_KEYS)
            if text and _SYSTEM.match(text):
                chat.messages.append(Message(ts, None, text, SYSTEM))
            elif has_media or not text or _ATTACHMENT.match(text):
                chat.messages.append(Message(ts, sender, "", MEDIA))
            else:
                chat.messages.append(Message(ts, sender, text, TEXT))
    chat.messages.sort(key=lambda m: m.ts)
    return chat


def _read(path: Path) -> bytes:
    check_size(path.stat().st_size, path.name)
    with open(path, "rb") as handle:
        return read_limited(handle, path.name)


def _load_json(data: bytes, label: str) -> dict:
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ChatWrappedError(
            f"'{label}' isn't valid JSON, so I can't read it. If you downloaded your "
            "Instagram data as HTML, request it again and choose the JSON format."
        ) from None


def _pick_thread(threads: dict[str, int], wanted: str | None, titles) -> tuple[str, str | None]:
    """Choose one conversation folder. Returns (key, note)."""
    if wanted:
        needle = wanted.lower()
        hits = [k for k in threads if needle in k.lower() or needle in titles(k).lower()]
        if not hits:
            raise ChatWrappedError(
                f"No Instagram conversation matches '{wanted}'. "
                "Run again without --chat to use the biggest one, or check the spelling."
            )
        return max(hits, key=lambda k: threads[k]), None
    key = max(threads, key=lambda k: threads[k])
    note = None
    if len(threads) > 1:
        note = (
            f"This export has {len(threads)} conversations. I picked the biggest one. "
            'Add --chat "name" to pick another.'
        )
    return key, note


class InstagramParser:
    name = "instagram"

    def sniff(self, path: Path) -> bool:
        if path.is_dir():
            return any(True for _ in path.rglob("message_*.json"))
        suffix = path.suffix.lower()
        if suffix == ".zip":
            try:
                with zipfile.ZipFile(path) as zf:
                    return any(_MESSAGE_FILE.search(n) for n in zf.namelist())
            except zipfile.BadZipFile:
                return False
        if suffix == ".json":
            try:
                with open(path, "rb") as f:
                    head = f.read(200_000)
            except OSError:
                return False
            return b'"messages"' in head and (b'"sender_name"' in head or b'"participants"' in head)
        return False

    def parse(self, path: Path, chat: str | None = None, tz=None, **_ignored) -> Chat:
        note = None
        if path.is_dir():
            threads: dict[str, int] = {}
            for f in path.rglob("message_*.json"):
                threads[str(f.parent)] = threads.get(str(f.parent), 0) + f.stat().st_size
            if not threads:
                raise ChatWrappedError("I found no message_1.json files in that folder.")

            def title_of(key: str) -> str:
                first = sorted(Path(key).glob("message_*.json"))[0]
                return fix_text(str(_load_json(_read(first), first.name).get("title", "")))

            key, note = _pick_thread(threads, chat, title_of)
            if threads[key] > MAX_TOTAL_BYTES:
                raise too_big(path.name)
            files = sorted(Path(key).glob("message_*.json"))
            docs = [_load_json(_read(f), f.name) for f in files]
        elif path.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(path) as zf:
                    members = [n for n in zf.namelist() if _MESSAGE_FILE.search(n)]
                    threads = {}
                    for n in members:
                        parent = str(PurePosixPath(n).parent)
                        threads[parent] = threads.get(parent, 0) + zf.getinfo(n).file_size
                    if not threads:
                        raise ChatWrappedError(
                            "This zip has no Instagram messages in JSON format. Request your "
                            "download again and choose 'JSON' as the format."
                        )

                    def title_of(key: str) -> str:
                        first = sorted(n for n in members if str(PurePosixPath(n).parent) == key)[0]
                        with zf.open(first) as handle:
                            return fix_text(str(_load_json(read_limited(handle, path.name), first).get("title", "")))

                    key, note = _pick_thread(threads, chat, title_of)
                    if threads[key] > MAX_TOTAL_BYTES:
                        raise too_big(path.name)
                    docs = [
                        _load_json(read_limited(zf.open(n), path.name), n)
                        for n in sorted(members)
                        if str(PurePosixPath(n).parent) == key
                    ]
            except zipfile.BadZipFile:
                raise ChatWrappedError(
                    f"'{path.name}' is damaged or isn't really a zip file. Try downloading it again."
                ) from None
        else:
            files = [path]
            if re.fullmatch(r"message_\d+\.json", path.name):
                files = sorted(path.parent.glob("message_*.json"))
            docs = [_load_json(_read(f), f.name) for f in files]

        result = parse_documents(docs, tz=tz)
        if note:
            result.notes.append(note)
        return result


PARSER = InstagramParser()
