import sqlite3
from datetime import datetime, timezone

import pytest

from chatwrapped.model import MEDIA, SYSTEM, TEXT, ChatWrappedError
from chatwrapped.parsers import load_chat
from chatwrapped.parsers.imessage import text_from_attributed_body

APPLE_EPOCH = 978307200


def ns(dt: datetime) -> int:
    return int((dt.replace(tzinfo=timezone.utc).timestamp() - APPLE_EPOCH) * 1_000_000_000)


def body(text: str) -> bytes:
    raw = text.encode()
    return b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x08NSString\x01\x94\x84\x01+" + bytes([len(raw)]) + raw + b"\x86\x84"


@pytest.fixture
def chat_db(tmp_path):
    path = tmp_path / "chat.db"
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT);
        CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier TEXT, display_name TEXT);
        CREATE TABLE message (ROWID INTEGER PRIMARY KEY, date INTEGER, is_from_me INTEGER, text TEXT,
            attributedBody BLOB, handle_id INTEGER, cache_has_attachments INTEGER, associated_message_type INTEGER);
        CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
        INSERT INTO handle VALUES (1, '+15550100'), (2, 'pat@example.com');
        INSERT INTO chat VALUES (1, '+15550100', ''), (2, 'chat999', 'Book Club');
        """
    )
    rows = [
        (1, ns(datetime(2026, 4, 1, 9, 0)), 1, "hey", None, 0, 0, 0),
        (2, ns(datetime(2026, 4, 1, 9, 1)), 0, None, body("hello from the blob"), 1, 0, 0),
        (3, ns(datetime(2026, 4, 1, 9, 2)), 0, None, None, 1, 1, 0),
        (4, ns(datetime(2026, 4, 1, 9, 3)), 1, "Loved “hello from the blob”", None, 0, 0, 2000),
        (5, ns(datetime(2026, 4, 2, 9, 0)), 0, "club tonight", None, 2, 0, 0),
    ]
    con.executemany("INSERT INTO message VALUES (?,?,?,?,?,?,?,?)", rows)
    con.executemany("INSERT INTO chat_message_join VALUES (?,?)", [(1, 1), (1, 2), (1, 3), (1, 4), (2, 5)])
    con.commit()
    con.close()
    return path


def test_attributed_body_text():
    assert text_from_attributed_body(body("hi \U0001F602")) == "hi \U0001F602"
    assert text_from_attributed_body(None) == ""
    assert text_from_attributed_body(b"garbage") == ""


def test_reads_biggest_chat(chat_db):
    chat = load_chat(str(chat_db), tz=timezone.utc)
    human = chat.human()
    assert chat.source == "imessage"
    assert [(m.sender, m.kind) for m in human] == [("You", TEXT), ("+15550100", TEXT), ("+15550100", MEDIA)]
    assert human[1].text == "hello from the blob"
    assert human[0].ts == datetime(2026, 4, 1, 9, 0)
    assert sum(m.kind == SYSTEM for m in chat.messages) == 1  # the tapback
    assert any("--rename" in n for n in chat.notes)


def test_pick_chat_by_name(chat_db):
    chat = load_chat(str(chat_db), chat="book", tz=timezone.utc)
    assert chat.title == "Book Club"
    assert [m.sender for m in chat.human()] == ["pat@example.com"]
    with pytest.raises(ChatWrappedError, match="No iMessage conversation"):
        load_chat(str(chat_db), chat="nope")


def test_unreadable_database_explains_full_disk_access(tmp_path):
    import os

    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        pytest.skip("needs a user who can be refused a file")
    fake = tmp_path / "chat.db"
    fake.write_bytes(b"SQLite format 3\x00" + b"\x00" * 200)
    fake.chmod(0)  # what macOS privacy protection looks like: the file is there but can't be read
    try:
        with pytest.raises(ChatWrappedError, match="Full Disk Access"):
            load_chat(str(fake), fmt="imessage")
    finally:
        fake.chmod(0o600)
