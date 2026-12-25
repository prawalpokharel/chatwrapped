"""One test per defect that was once found, so none of them comes back."""

import io
import json
import os
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from chatwrapped.cards import Card, Row, build_cards
from chatwrapped.cli import main
from chatwrapped.model import MEDIA, SYSTEM, TEXT, Chat, Message
from chatwrapped.parsers import load_chat
from chatwrapped.parsers.whatsapp import parse_text
from chatwrapped.png import MARGIN, W, _emoji_tile, emoji_supported, render_card
from chatwrapped.stats import compute
from chatwrapped.textutil import find_emojis

FIX = Path(__file__).parent / "fixtures"


# --- messages that look like group events must still count ----------------

def test_one_to_one_chat_keeps_messages_that_sound_like_group_events():
    chat = load_chat(str(FIX / "WhatsApp Chat with Noor.txt"))
    assert chat.title == "Noor"
    texts = [m.text for m in chat.human() if m.sender == "Noor"]
    assert texts == ["hey", "then he left", "I added sugar to it", "we joined"]
    assert [m.kind for m in chat.messages].count(SYSTEM) == 1  # only the deleted message


def test_android_group_events_without_a_sender_are_still_system_lines():
    chat = parse_text('01/03/2026, 09:00 - Ana added Ben\n01/03/2026, 09:01 - Ben left\n01/03/2026, 09:02 - Ana: hi\n')
    assert [m.kind for m in chat.messages] == [SYSTEM, SYSTEM, TEXT]


# --- anonymize (the thorough check lives in test_privacy.py) ----------------

def test_anonymize_shows_no_words_from_the_chat(tmp_path, capsys):
    out = tmp_path / "out"
    code = main([str(FIX / "whatsapp_names_in_text.txt"), "--anonymize", "--json", "--quote", "--no-open", "--no-png", "-o", str(out)])
    assert code == 0
    outputs = {
        "story.html": (out / "story.html").read_text(encoding="utf-8"),
        "stats.json": (out / "stats.json").read_text(encoding="utf-8"),
        "terminal": capsys.readouterr().out,
    }
    for name, text in outputs.items():
        for token in ("zelda", "fitzgerald", "omar", "haddad", "zel", "zeldaaa", "haddads", "cake", "amazing"):
            assert not re.search(rf"\\b{token}\\b", text, re.I), f"'{token}' leaked into {name}"
        assert "writing a very long message" not in text, f"raw message text leaked into {name}"
    stats = json.loads(outputs["stats.json"])
    assert stats["longest_message"]["text"] is None and stats["top_words"] == []


def test_without_anonymize_words_are_counted_and_the_quote_is_opt_in():
    chat = load_chat(str(FIX / "whatsapp_names_in_text.txt"))
    assert "zelda's" in {w["word"] for w in compute(chat)["top_words"]}
    assert compute(chat)["longest_message"]["text"] is None
    assert compute(chat, keep_text=True)["longest_message"]["text"].startswith("Dear Omar")


# --- dates ----------------------------------------------------------------

def test_us_dates_within_one_month_are_read_month_first():
    chat = load_chat(str(FIX / "whatsapp_us_one_month.txt"))
    assert [(m.ts.month, m.ts.day) for m in chat.human()] == [(3, 1), (3, 1), (3, 5), (3, 12)]
    assert not chat.notes


def test_truly_ambiguous_dates_say_so_and_name_the_flag(capsys, tmp_path):
    chat = load_chat(str(FIX / "whatsapp_one_day.txt"))
    assert chat.human()[0].ts == datetime(2025, 4, 3, 9, 0)
    assert any("--date-order mdy" in n for n in chat.notes)
    main([str(FIX / "whatsapp_one_day.txt"), "--no-open", "--no-png", "-o", str(tmp_path / "o")])
    assert "--date-order mdy" in capsys.readouterr().out
    assert not load_chat(str(FIX / "whatsapp_one_day.txt"), date_order="mdy").notes


def test_us_style_single_day_defaults_to_month_first_with_a_note():
    chat = parse_text("3/4/25, 9:00 AM - Kim: hi\n3/4/25, 9:01 AM - Lee: yo\n")
    assert chat.human()[0].ts == datetime(2025, 3, 4, 9, 0)
    assert any("--date-order dmy" in n for n in chat.notes)


# --- names and locales ----------------------------------------------------

def test_names_containing_a_colon():
    chat = load_chat(str(FIX / "whatsapp_colon_names.txt"))
    assert set(chat.participants) == {"Dr. Strange: MD", "Mom ❤️"}
    texts = [m.text for m in chat.human()]
    assert "hello there" in texts and "note: buy milk" in texts


def test_french_iphone_media_lines():
    chat = load_chat(str(FIX / "whatsapp_ios_french.txt"))
    assert [m.kind for m in chat.human()] == [TEXT, MEDIA, MEDIA, MEDIA, TEXT]
    assert chat.human()[0].ts == datetime(2025, 3, 1, 9, 0)


def test_korean_dates_and_am_pm_before_the_time():
    chat = load_chat(str(FIX / "whatsapp_android_korean.txt"))
    assert [m.ts for m in chat.human()] == [
        datetime(2025, 3, 1, 9, 0), datetime(2025, 3, 1, 21, 4), datetime(2025, 3, 2, 0, 5)]
    assert [m.kind for m in chat.human()] == [TEXT, MEDIA, TEXT]


@pytest.mark.parametrize("line", [
    "‎image omitted", "<Media omitted>", "<Multimedia omitido>", "‎imagen omitida",
    "‎Bild weggelassen", "‎immagine omessa", "‎imagem ocultada", "‎afbeelding weggelaten",
    "IMG-0001.jpg (file attached)", "‎sticker omis", "‎<attached: 0001.jpg>",
])
def test_media_placeholders_across_languages(line):
    chat = parse_text(f"[13/03/2025, 21:04:11] Ana: {line}\n")
    assert chat.messages[0].kind == MEDIA


# --- emoji ----------------------------------------------------------------

def test_heart_with_and_without_variation_selector_is_one_emoji():
    assert find_emojis("❤ and ❤️") == ["❤️", "❤️"]
    stats = compute(load_chat(str(FIX / "whatsapp_colon_names.txt")))
    assert [(e["emoji"], e["count"]) for e in stats["top_emojis"]] == [("❤️", 1)]


@pytest.mark.skipif(not emoji_supported(), reason="no colour emoji font on this machine")
@pytest.mark.parametrize("sequence, first_part", [
    ("\U0001F44D\U0001F3FD", "\U0001F44D"),  # thumbs up, medium skin tone
    ("\U0001F468‍\U0001F469‍\U0001F467", "\U0001F468"),  # family
    ("\U0001F3F3️‍\U0001F308", "\U0001F3F3️"),  # rainbow flag
])
def test_emoji_sequences_draw_as_one_picture(sequence, first_part):
    whole, part = _emoji_tile(sequence, 96), _emoji_tile(first_part, 96)
    assert whole is not None
    assert whole.width <= 96 * 1.6, "drawn as several glyphs side by side"
    assert whole.tobytes() != part.tobytes(), "drawn as its first part only"


# --- long names -----------------------------------------------------------

def _edges(img):
    return img.crop((0, 120, MARGIN - 12, 1800)).tobytes(), img.crop((W - MARGIN + 12, 120, W, 1800)).tobytes()


def test_awards_card_truncates_very_long_names():
    long_name = "Maximiliano Alejandro Fernandez Rodriguez de la Santisima Trinidad III"
    assert len(long_name) == 70
    def awards(name):
        return Card("awards", "The Awards", "And the trophies go to", rows=[Row("The Carry", name), Row("Night Owl", name)])
    assert _edges(render_card(awards(long_name))) == _edges(render_card(awards("Al")))
    big = Card("carry", "The Carry", "Who carries?", big=long_name, rows=[Row(long_name, "1,234", 1.0)])
    assert _edges(render_card(big)) == _edges(render_card(Card("carry", "The Carry", "Who carries?", big="Al", rows=[Row("Al", "1", 1.0)])))


# --- wording --------------------------------------------------------------

def test_singular_wording_for_one_message(tmp_path, capsys):
    one = tmp_path / "solo.txt"
    one.write_text("13/03/2025, 21:04 - Solo Sam: hello\n")
    assert main([str(one), "--no-open", "--no-png", "-o", str(tmp_path / "o")]) == 0
    printed = capsys.readouterr().out
    assert "1 message " in printed and "1 person" in printed
    assert "1 messages" not in printed and "1 people" not in printed
    assert "message from 1 person" in (tmp_path / "o" / "story.html").read_text(encoding="utf-8")


def test_reply_time_tie_names_no_speed_winner():
    t = datetime(2026, 1, 1, 10, 0)
    msgs = [Message(t + timedelta(minutes=i), "Ana" if i % 2 == 0 else "Ben", "hi") for i in range(60)]
    stats = compute(Chat("x", "whatsapp", msgs))
    assert stats["awards"]["speed"] is None
    assert "reply" not in {c.id for c in build_cards(stats)}


# --- errors ---------------------------------------------------------------

def _run_expecting_error(args, capsys):
    assert main(args + ["--no-open"]) == 1
    err = capsys.readouterr().err
    assert "Traceback" not in err and "Error:" not in err and "Errno" not in err
    return err


def test_password_protected_zip(tmp_path, capsys):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("_chat.txt", "13/03/2025, 21:04 - Ana: hi\n")
    data = bytearray(buf.getvalue())
    for sig, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # set the "encrypted" flag
        data[data.index(sig) + offset] |= 1
    path = tmp_path / "locked.zip"
    path.write_bytes(data)
    assert "password-protected" in _run_expecting_error([str(path)], capsys)


def test_corrupt_zip_gets_the_damaged_message(tmp_path, capsys):
    path = tmp_path / "WhatsApp Chat - Friends.zip"
    path.write_bytes(b"PK\x03\x04 this is not a real zip")
    assert "damaged" in _run_expecting_error([str(path)], capsys)


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="needs file permissions")
def test_unreadable_file(tmp_path, capsys):
    path = tmp_path / "chat.txt"
    path.write_text("13/03/2025, 21:04 - Ana: hi\n")
    path.chmod(0)
    try:
        assert "not allowed to open" in _run_expecting_error([str(path)], capsys)
    finally:
        path.chmod(0o600)


def test_out_pointing_at_a_file(tmp_path, capsys):
    target = tmp_path / "report"
    target.write_text("already here")
    err = _run_expecting_error([str(FIX / "whatsapp_android_known.txt"), "-o", str(target)], capsys)
    assert "is a file" in err
    assert target.read_text() == "already here"
