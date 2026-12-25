"""Parser plugins.

A parser is a module-level object with three things:

    name            short id used by ``--format``
    sniff(path)     True when the path looks like this parser's export
    parse(path, **options) -> Chat

To add a new source, write a module with a parser object and append it to
``PARSERS`` below. Nothing else in the tool needs to change.
"""

from __future__ import annotations

import zipfile
import zlib
from pathlib import Path

from ..model import Chat, ChatWrappedError
from . import imessage, instagram, whatsapp

PARSERS = [whatsapp.PARSER, instagram.PARSER, imessage.PARSER]


def names() -> list[str]:
    return [p.name for p in PARSERS]


def load_chat(path: str, fmt: str | None = None, **options) -> Chat:
    """Find the right parser for ``path`` and return the parsed chat."""
    if path.lower() == "imessage":
        fmt = "imessage"
        p = imessage.default_db_path()
    else:
        p = Path(path).expanduser()
        if not p.exists():
            raise ChatWrappedError(
                f"I can't find a file called '{path}'.\n"
                "Tip: drag the exported file from your Downloads folder into the "
                "terminal window after typing 'chatwrapped ' and the full path fills in for you."
            )

    try:
        return _load(p, fmt, options)
    except ChatWrappedError:
        raise
    except PermissionError:
        raise ChatWrappedError(
            f"I'm not allowed to open '{p.name}'. Check that the file belongs to you, or copy it "
            "to your Desktop and try the copy."
        ) from None
    except zipfile.BadZipFile:
        raise ChatWrappedError(_DAMAGED_ZIP.format(name=p.name)) from None
    except RuntimeError as exc:
        if "password" in str(exc).lower() or "encrypted" in str(exc).lower():
            raise ChatWrappedError(
                f"'{p.name}' is a password-protected zip, and I can't open those. Unzip it yourself "
                "(double-click it and type the password), then run chatwrapped on the chat file inside."
            ) from None
        raise
    except (zlib.error, EOFError):
        raise ChatWrappedError(_DAMAGED_ZIP.format(name=p.name)) from None
    except OSError as exc:
        raise ChatWrappedError(
            f"I couldn't read '{p.name}' ({exc.strerror or 'the file could not be opened'})."
        ) from None


_DAMAGED_ZIP = (
    "'{name}' is damaged or isn't really a zip file, so I can't open it. "
    "Export the chat again and use the fresh file."
)


def _load(p: Path, fmt: str | None, options: dict) -> Chat:
    if p.is_file() and p.suffix.lower() != ".db":  # the Messages database has its own, clearer error
        with open(p, "rb") as handle:  # fail early, and clearly, if the file can't be read
            handle.read(1)
        if p.suffix.lower() == ".zip" and not zipfile.is_zipfile(p):
            raise zipfile.BadZipFile(p.name)

    if fmt:
        for parser in PARSERS:
            if parser.name == fmt:
                return _checked(parser.parse(p, **options))
        raise ChatWrappedError(f"Unknown format '{fmt}'. Choose one of: {', '.join(names())}.")

    for parser in PARSERS:
        if parser.sniff(p):
            return _checked(parser.parse(p, **options))

    raise ChatWrappedError(
        f"'{p.name}' doesn't look like a chat export I understand.\n"
        "I can read:\n"
        "  - WhatsApp: the .zip or .txt you get from 'Export chat'\n"
        "  - Instagram: the .zip from 'Download your information' (JSON format), "
        "or a message_1.json file from inside it\n"
        "  - iMessage (macOS): run 'chatwrapped imessage'\n"
        "The README shows how to export a chat in three steps."
    )


def _checked(chat: Chat) -> Chat:
    if not chat.human():
        raise ChatWrappedError(
            "I opened the file but found no messages in it.\n"
            "If this is a WhatsApp export, make sure it is the chat's .txt or .zip "
            "(not a backup file). If it is an Instagram export, make sure you chose "
            "the JSON format, not HTML."
        )
    chat.messages.sort(key=lambda m: m.ts)
    return chat
