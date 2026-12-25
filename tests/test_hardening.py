"""Hostile input, fair awards, timezones, masking and wording."""

import json
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from chatwrapped import limits
from chatwrapped.anonymize import mask_contacts, masked
from chatwrapped.cards import build_cards
from chatwrapped.cli import main
from chatwrapped.model import MEDIA, SYSTEM, TEXT, Chat, Message
from chatwrapped.parsers import load_chat
from chatwrapped.parsers.whatsapp import parse_text
from chatwrapped.png import _emoji_tile, emoji_supported
from chatwrapped.stats import compute
from chatwrapped.textutil import find_emojis, find_words

FIX = Path(__file__).parent / "fixtures"
T0 = datetime(2026, 5, 4, 12, 0)


def chat_of(rows) -> Chat:
    """rows: (minutes after T0, sender, text)"""
    return Chat("Test", "whatsapp", [Message(T0 + timedelta(minutes=m), who, text) for m, who, text in rows])


def filler(count: int, start: int = 0, step: int = 3, people=("Ana", "Ben")):
    return [(start + i * step, people[i % len(people)], "ok") for i in range(count)]


# --- hangs ------------------------------------------------------------------

def test_a_message_of_80000_spaces_parses_at_once():
    raw = "13/03/2025, 21:04 - Ana: hi" + " " * 80_000 + "<This message was edited>\n13/03/2025, 21:05 - Ben: yo\n"
    started = time.perf_counter()
    chat = parse_text(raw)
    assert time.perf_counter() - started < 2
    assert [m.text for m in chat.human()] == ["hi", "yo"]


def test_a_megabyte_line_is_cut_short_not_chewed_on(tmp_path):
    path = tmp_path / "chat.txt"
    path.write_text("13/03/2025, 21:04 - Ana: " + "a " * 600_000 + "\n13/03/2025, 21:05 - Ben: yo\n")
    started = time.perf_counter()
    chat = load_chat(str(path))
    assert time.perf_counter() - started < 3
    assert len(chat.human()) == 2
    assert len(chat.human()[0].text) <= limits.MAX_LINE_BYTES
    assert compute(chat)["total_messages"] == 2


@pytest.mark.parametrize("zipped", [True, False])
def test_oversized_text_is_refused_politely(tmp_path, capsys, monkeypatch, zipped):
    monkeypatch.setattr(limits, "MAX_TOTAL_BYTES", 50_000)
    body = "".join(f"13/03/2025, 21:{i % 60:02d} - Ana: message number {i}\n" for i in range(3000))
    path = tmp_path / ("big.zip" if zipped else "big.txt")
    if zipped:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("_chat.txt", body)
    else:
        path.write_text(body)
    assert main([str(path), "--no-open", "-o", str(tmp_path / "o")]) == 1
    err = capsys.readouterr().err
    assert "more than" in err and "Traceback" not in err


def test_oversized_instagram_json_is_refused(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(limits, "MAX_TOTAL_BYTES", 2_000)
    doc = {"title": "x", "messages": [{"sender_name": "A", "timestamp_ms": 1767225600000 + i, "content": "hello there"} for i in range(200)]}
    path = tmp_path / "message_1.json"
    path.write_text(json.dumps(doc))
    assert main([str(path), "--no-open", "-o", str(tmp_path / "o")]) == 1
    assert "more than" in capsys.readouterr().err


# --- fair awards ------------------------------------------------------------

def test_one_late_message_makes_nobody_a_night_owl():
    rows = filler(60) + [(60 * 14 + 30, "Cy", "can't sleep")]  # one message at 2:30 AM
    stats = compute(chat_of(rows))
    assert stats["late_night"][0] == {"name": "Cy", "count": 1, "messages": 1, "share": 1.0}
    assert stats["awards"]["night_owl"] is None
    assert "night" not in {c.id for c in build_cards(stats)}


def test_a_real_night_owl_still_wins():
    day = filler(80, people=("Ana", "Ben", "Cy"))
    night = [(60 * 13 + i, "Cy", "awake") for i in range(12)]  # 1 AM
    stats = compute(chat_of(day + night))
    assert stats["awards"]["night_owl"] == "Cy"


def test_one_quick_reply_wins_no_speed_award():
    rows = [(i * 10, "Ana" if i % 2 == 0 else "Ben", "ok") for i in range(40)]
    rows.append((401, "Cy", "first!"))  # a single reply, one minute after Ben
    stats = compute(chat_of(sorted(rows)))
    assert {r["name"]: r["replies"] for r in stats["reply_median"]}["Cy"] == 1
    assert stats["awards"]["speed"] is None


def test_double_texting_does_not_shorten_the_reply_time():
    rows = []
    for i in range(12):
        base = i * 100
        rows += [(base, "Ana", "hello"), (base + 30, "Ana", "hello??"), (base + 31, "Ben", "sorry"), (base + 33, "Ana", "fine")]
    stats = compute(chat_of(rows), gap_hours=1)
    medians = {r["name"]: r["seconds"] for r in stats["reply_median"]}
    assert medians["Ben"] == 31 * 60  # counted from Ana's first unanswered message, not her second
    assert medians["Ana"] == 2 * 60
    assert stats["awards"]["speed"] == "Ana"


def test_a_shared_month_of_silence_blames_nobody():
    before = filler(40)
    after = [(60 * 24 * 30 + m, who, text) for m, who, text in filler(40)]
    stats = compute(chat_of(before + after))
    assert stats["longest_silence"]["seconds"] > 29 * 86400
    assert stats["awards"]["ghost"] is None
    cards = {c.id: c for c in build_cards(stats)}
    assert "ghost" not in cards
    silence = cards["silence"]
    text = f"{silence.title} {silence.big} {silence.sub}"
    assert "Ana" not in text and "Ben" not in text


def test_a_real_ghost_is_someone_the_chat_went_on_without():
    rows = [(0, "Cy", "bye"), (1, "Ana", "ok")] + filler(60, start=10, step=120) + [(60 * 24 * 8, "Cy", "back")]
    stats = compute(chat_of(rows))
    assert stats["awards"]["ghost"] == "Cy"
    ghost = {c.id: c for c in build_cards(stats)}["ghost"]
    assert ghost.big == "Cy" and "messages went by" in ghost.sub


def test_a_near_tie_for_most_messages_is_called_a_tie():
    stats = compute(chat_of(filler(101)))  # 51 against 50
    assert stats["awards"]["carry"] is None
    carry = {c.id: c for c in build_cards(stats)}["carry"]
    assert carry.big == "It's a tie"


def test_awards_in_stats_json_and_multi_year_wording(tmp_path):
    rows = filler(30) + [(60 * 24 * 400, "Ana", " ".join(["word"] * 20))]
    stats = compute(chat_of(rows))
    assert stats["spans_years"]
    cards = {c.id: c for c in build_cards(stats)}
    assert "year" not in cards["essay"].title.lower()
    assert "2027" in cards["essay"].sub


# --- timezone ---------------------------------------------------------------

def test_timezone_option_moves_instagram_hours(tmp_path, capsys):
    out = tmp_path / "o"
    args = [str(FIX / "instagram_message_1.json"), "--json", "--no-open", "--no-png", "-o", str(out)]
    assert main(args + ["--timezone", "UTC"]) == 0
    utc = json.loads((out / "stats.json").read_text(encoding="utf-8"))
    assert "Times   UTC" in capsys.readouterr().out
    assert main(args + ["--timezone", "Asia/Tokyo"]) == 0
    tokyo = json.loads((out / "stats.json").read_text(encoding="utf-8"))
    assert utc["by_hour"][0] == 2 and tokyo["by_hour"][9] == 2  # midnight UTC is 9 AM in Tokyo
    assert "Asia/Tokyo" in tokyo["times"]


def test_default_timezone_is_named_on_screen(tmp_path, capsys):
    assert main([str(FIX / "instagram_message_1.json"), "--no-open", "--no-png", "-o", str(tmp_path / "o")]) == 0
    assert "this computer's timezone" in capsys.readouterr().out


def test_unknown_timezone_and_whatsapp_note(tmp_path, capsys):
    assert main([str(FIX / "instagram_message_1.json"), "--timezone", "Mars/Olympus", "--no-open"]) == 1
    assert "don't know a timezone" in capsys.readouterr().err
    assert main([str(FIX / "whatsapp_android_known.txt"), "--timezone", "UTC", "--no-open", "--no-png", "-o", str(tmp_path / "o")]) == 0
    out = capsys.readouterr().out
    assert "as written in the export" in out and "no effect on WhatsApp" in out


# --- phone numbers and quotes -----------------------------------------------

def test_phone_numbers_are_masked_by_default(tmp_path, capsys):
    rows = [f"13/03/2025, {10 + i // 60:02d}:{i % 60:02d} - {'+1 555 867 5309' if i % 3 else 'Ana'}: hello there" for i in range(60)]
    path = tmp_path / "chat.txt"
    path.write_text("\n".join(rows) + "\n")
    out = tmp_path / "o"
    assert main([str(path), "--json", "--no-open", "--no-png", "-o", str(out)]) == 0
    text = (out / "story.html").read_text(encoding="utf-8") + (out / "stats.json").read_text(encoding="utf-8") + capsys.readouterr().out
    assert "867" not in text and "5309" not in text
    assert "Phone ••09" in text
    assert main([str(path), "--show-numbers", "--no-open", "--no-png", "-o", str(out)]) == 0
    assert "+1 555 867 5309" in (out / "story.html").read_text(encoding="utf-8")


def test_masking_keeps_different_numbers_apart():
    assert masked("+44 7700 900123") == "Phone ••23"
    assert masked("pat@example.com") == "p•••@•••"
    assert masked("Area 51") is None and masked("Ana") is None
    chat = mask_contacts(chat_of([(0, "+1 555 000 1109", "a"), (1, "+1 555 222 3309", "b"), (2, "Ana", "c")]))
    assert sorted(chat.participants) == ["Ana", "Phone ••09", "Phone ••09 #2"]


def test_the_message_quote_is_opt_in(tmp_path, capsys):
    out = tmp_path / "o"
    args = [str(FIX / "whatsapp_names_in_text.txt"), "--json", "--no-open", "--no-png", "-o", str(out)]
    assert main(args) == 0
    plain = (out / "story.html").read_text(encoding="utf-8") + (out / "stats.json").read_text(encoding="utf-8")
    assert "writing a very long message" not in plain
    assert "Look them over before posting" in capsys.readouterr().out
    assert main(args + ["--quote"]) == 0
    assert "writing a very long message" in (out / "story.html").read_text(encoding="utf-8")
    assert "a message quote" in capsys.readouterr().out


# --- smaller things ---------------------------------------------------------

def test_subject_change_with_a_colon_is_not_a_person():
    chat = parse_text(
        '31.12.25, 21:41 - Jürgen hat den Betreff zu „Trip: Goa“ geändert\n'
        '31.12.25, 21:42 - Ana changed the subject to "Trip: Goa"\n'
        '31.12.25, 21:43 - Jürgen: los geht\'s\n'
        '31.12.25, 21:44 - Mike "Mikey" S: I am a real person\n'
    )
    assert chat.participants == ["Jürgen", 'Mike "Mikey" S']
    assert [m.kind for m in chat.messages] == [SYSTEM, SYSTEM, TEXT, TEXT]


@pytest.mark.parametrize("line", [
    "Diese Nachricht wurde gelöscht.", "Se eliminó este mensaje.", "Ce message a été supprimé",
    "Mensagem apagada", "Questo messaggio è stato eliminato", "Dit bericht is verwijderd.", "This message was deleted",
])
def test_deleted_lines_in_other_languages_are_not_messages(line):
    chat = parse_text(f"13/03/2025, 21:04 - Ana: {line}\n13/03/2025, 21:05 - Ana: hola\n")
    assert [m.kind for m in chat.messages] == [SYSTEM, TEXT]


def test_polls_and_locations_count_as_messages_but_not_words():
    chat = parse_text(
        "13/03/2025, 21:04 - Ana: POLL:\nDinner where?\nOPTION: Tacos (2 votes)\nOPTION: Sushi (1 vote)\n"
        "13/03/2025, 21:05 - Ben: location: https://maps.google.com/?q=1.0,2.0\n"
        "13/03/2025, 21:06 - Ana: tacos tacos tacos\n"
    )
    assert [m.kind for m in chat.human()] == [MEDIA, MEDIA, TEXT]
    assert [w["word"] for w in compute(chat)["top_words"]] == ["tacos"]


ENGLAND = "\U0001F3F4\U000E0067\U000E0062\U000E0065\U000E006E\U000E0067\U000E007F"


def test_england_flag_is_one_emoji():
    assert find_emojis(f"come on {ENGLAND}!") == [ENGLAND]
    assert find_words(f"come on {ENGLAND} england") == ["england"]


@pytest.mark.skipif(not emoji_supported(), reason="no colour emoji font on this machine")
def test_england_flag_is_not_drawn_as_a_black_flag():
    assert _emoji_tile(ENGLAND, 96).tobytes() != _emoji_tile("\U0001F3F4", 96).tobytes()


def test_demo_leaves_no_temp_folder_behind(tmp_path):
    def leftovers():
        return {p.name for p in Path(tempfile.gettempdir()).glob("chatwrapped-*")}

    before = leftovers()
    assert main(["--demo", "--no-open", "--no-png", "-o", str(tmp_path / "o")]) == 0
    assert leftovers() == before


def test_hostile_message_database_gets_a_plain_error_or_is_tolerated(tmp_path, capsys):
    path = tmp_path / "chat.db"
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id);
        CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier, display_name);
        CREATE TABLE message (ROWID INTEGER PRIMARY KEY, date, is_from_me, text, attributedBody, handle_id,
            cache_has_attachments, associated_message_type);
        CREATE TABLE chat_message_join (chat_id, message_id);
        INSERT INTO handle VALUES (1, x'00ff'), (2, 12345);
        INSERT INTO chat VALUES (1, 42, x'beef');
        INSERT INTO message VALUES (1, 'not a date', 'yes', x'deadbeef', 'text not blob', 1, 'x', 'y');
        INSERT INTO message VALUES (2, 9e99, 0, 77, x'00', 2, NULL, 2000.5);
        INSERT INTO message VALUES (3, 700000000000000000, 1, 'a normal message', NULL, 0, 0, 0);
        INSERT INTO chat_message_join VALUES (1, 1), (1, 2), (1, 3);
        """
    )
    con.commit()
    con.close()
    code = main([str(path), "--no-open", "--no-png", "-o", str(tmp_path / "o")])
    captured = capsys.readouterr()
    assert code in (0, 1)
    assert "Traceback" not in captured.err and "TypeError" not in captured.err


def test_source_package_ships_the_test_fixtures():
    manifest = (Path(__file__).parent.parent / "MANIFEST.in").read_text()
    assert "graft tests" in manifest and "graft examples" in manifest
