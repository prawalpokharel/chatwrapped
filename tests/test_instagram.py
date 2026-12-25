import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest

from chatwrapped.model import MEDIA, SYSTEM, TEXT, ChatWrappedError
from chatwrapped.parsers import load_chat
from chatwrapped.parsers.instagram import fix_text

FIX = Path(__file__).parent / "fixtures"
ONE = FIX / "instagram_message_1.json"


def test_fix_text_repairs_mojibake_and_leaves_good_text_alone():
    assert fix_text("JosÃ©") == "José"
    assert fix_text("ð\u009f\u0098\u0082") == "\U0001F602"
    assert fix_text("already fine \U0001F602") == "already fine \U0001F602"
    assert fix_text("José") == "José"


def test_single_json_file():
    chat = load_chat(str(ONE), tz=timezone.utc)
    human = chat.human()
    assert chat.source == "instagram"
    assert chat.title == "José García"
    # sorted oldest first even though the export is newest first
    assert [m.sender for m in human] == ["José García", "José García", "Mina", "Mina", "José García"]
    assert [m.kind for m in human] == [TEXT, MEDIA, TEXT, MEDIA, TEXT]
    assert human[0].text == "feliz año \U0001F389"
    assert human[2].text == "jajaja \U0001F602\U0001F602"
    assert human[4].text == "mañana café? ☕"
    assert human[0].ts == datetime(2026, 1, 1, 0, 0)
    # likes and reactions are not messages
    assert sum(m.kind == SYSTEM for m in chat.messages) == 2


def _export_zip(tmp_path):
    small = {
        "participants": [{"name": "Zed"}, {"name": "Mina"}],
        "title": "Zed",
        "messages": [{"sender_name": "Zed", "timestamp_ms": 1767225600000, "content": "yo"}],
    }
    path = tmp_path / "instagram-export.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.write(ONE, "your_instagram_activity/messages/inbox/josegarcia_123/message_1.json")
        zf.writestr("your_instagram_activity/messages/inbox/zed_456/message_1.json", json.dumps(small))
        zf.writestr("personal_information/personal_information.json", "{}")
    return path


def test_export_zip_picks_biggest_thread_and_says_so(tmp_path):
    chat = load_chat(str(_export_zip(tmp_path)), tz=timezone.utc)
    assert chat.title == "José García"
    assert any("2 conversations" in n for n in chat.notes)


def test_export_zip_chat_option(tmp_path):
    path = _export_zip(tmp_path)
    assert load_chat(str(path), chat="zed").title == "Zed"
    with pytest.raises(ChatWrappedError, match="No Instagram conversation matches"):
        load_chat(str(path), chat="nobody")


def test_export_folder_merges_message_files(tmp_path):
    thread = tmp_path / "messages" / "inbox" / "josegarcia_123"
    thread.mkdir(parents=True)
    (thread / "message_1.json").write_text(ONE.read_text())
    older = {"title": "x", "messages": [{"sender_name": "Mina", "timestamp_ms": 1700000000000, "content": "old one"}]}
    (thread / "message_2.json").write_text(json.dumps(older))
    chat = load_chat(str(tmp_path), tz=timezone.utc)
    assert len(chat.human()) == 6
    assert chat.human()[0].text == "old one"
