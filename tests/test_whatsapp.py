import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from chatwrapped.model import MEDIA, SYSTEM, TEXT, ChatWrappedError
from chatwrapped.parsers import load_chat
from chatwrapped.parsers.whatsapp import parse_text

FIX = Path(__file__).parent / "fixtures"


def people(chat):
    return {(m.sender, m.kind) for m in chat.human()}


def test_ios_format():
    chat = load_chat(str(FIX / "whatsapp_ios.txt"))
    human = chat.human()
    assert chat.source == "whatsapp"
    assert [m.sender for m in human] == ["Maya", "Dev", "Dev", "Maya", "Dev", "Maya", "Dev"]
    assert [m.kind for m in human] == [TEXT, TEXT, MEDIA, TEXT, TEXT, TEXT, MEDIA]
    # 12-hour clock: 11:59 PM, then 12:00 AM is the next day at hour 0
    assert human[0].ts == datetime(2025, 12, 30, 23, 59, 10)
    assert human[1].ts == datetime(2025, 12, 31, 0, 0, 5)
    assert human[4].ts == datetime(2025, 12, 31, 12, 30, 0)
    assert human[5].ts == datetime(2026, 1, 1, 0, 0, 1)


def test_ios_system_multiline_and_edited():
    chat = load_chat(str(FIX / "whatsapp_ios.txt"))
    system = [m.text for m in chat.messages if m.kind == SYSTEM]
    assert len(system) == 3  # encryption notice, group created, deleted message
    assert any("created group" in t for t in system)
    texts = [m.text for m in chat.human() if m.kind == TEXT]
    assert "bring:\n- snacks\n- the speaker" in texts
    assert "happy new year \U0001F389" in texts  # edit marker and hidden characters removed
    assert "I added you to the list" in texts  # a real message, not a group event


def test_android_format_and_system_lines():
    chat = load_chat(str(FIX / "whatsapp_android_known.txt"))
    assert len(chat.human()) == 12
    assert sum(m.kind == SYSTEM for m in chat.messages) == 3
    assert sum(m.kind == MEDIA for m in chat.messages) == 1
    longest = max(chat.human(), key=lambda m: len(m.text))
    assert longest.text.splitlines()[1].startswith("that continues on a second line")
    assert chat.human()[0].ts == datetime(2026, 3, 1, 9, 0)


def test_german_locale():
    chat = load_chat(str(FIX / "whatsapp_android_german.txt"))
    human = chat.human()
    assert [m.sender for m in human] == ["Jürgen", "Lena", "Lena", "Jürgen"]
    assert human[0].ts == datetime(2025, 12, 31, 21, 41)
    assert human[2].kind == MEDIA
    assert human[3].ts == datetime(2026, 1, 1, 0, 0)


def test_year_first_dates():
    chat = load_chat(str(FIX / "whatsapp_iso.txt"))
    assert [m.ts for m in chat.human()] == [
        datetime(2026, 2, 13, 8, 5),
        datetime(2026, 2, 13, 8, 6),
        datetime(2026, 2, 14, 22, 10),
    ]


def test_ambiguous_dates_use_time_order_and_can_be_forced():
    chat = load_chat(str(FIX / "whatsapp_ambiguous.txt"))
    assert [m.ts.month for m in chat.human()] == [1, 2, 3]
    forced = load_chat(str(FIX / "whatsapp_ambiguous.txt"), date_order="dmy")
    assert sorted(m.ts.month for m in forced.human()) == [1, 3, 5]


def test_day_first_detected_when_a_day_is_over_12():
    chat = parse_text("13/01/2026, 10:00 - A: hi\n14/01/2026, 10:00 - B: yo\n")
    assert chat.human()[0].ts == datetime(2026, 1, 13, 10, 0)


def test_zip_and_title_from_filename(tmp_path):
    path = tmp_path / "WhatsApp Chat - Trip Crew.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.write(FIX / "whatsapp_android_known.txt", "_chat.txt")
        zf.writestr("IMG-0001.jpg", b"not really a photo")
    chat = load_chat(str(path))
    assert chat.title == "Trip Crew"
    assert len(chat.human()) == 12


def test_friendly_errors(tmp_path):
    with pytest.raises(ChatWrappedError, match="can't find"):
        load_chat(str(tmp_path / "nope.zip"))
    notes = tmp_path / "notes.txt"
    notes.write_text("just my shopping list\nmilk\n")
    with pytest.raises(ChatWrappedError, match="doesn't look like a chat export"):
        load_chat(str(notes))
    broken = tmp_path / "chat.zip"
    broken.write_bytes(b"this is not a zip")
    with pytest.raises(ChatWrappedError):
        load_chat(str(broken), fmt="whatsapp")
