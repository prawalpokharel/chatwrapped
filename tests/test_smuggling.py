"""Text must not ride out of --anonymize dressed up as emoji.

Emoji are the one thing from messages that anonymous cards still show, so the
emoji matcher is the gate. These tests push letters through it in every
disguise Unicode offers: tag characters, flag letters, circled letters, and
ordinary characters followed by the "show as emoji" mark.
"""

import json
import random
import sqlite3
import zipfile
from datetime import datetime, timedelta

import pytest

from chatwrapped import limits
from chatwrapped._emoji_data import SEQUENCES
from chatwrapped.anonymize import mask_inside, masked
from chatwrapped.cli import main
from chatwrapped.model import ChatWrappedError
from chatwrapped.parsers import load_chat, whatsapp
from chatwrapped.textutil import FLAG_BUCKET, find_emojis, visible_text

VS = "️"
ENGLAND = "\U0001F3F4\U000E0067\U000E0062\U000E0065\U000E006E\U000E0067\U000E007F"
RGI_CODE_POINTS = {chr(int(code, 16)) for entry in SEQUENCES.split() for code in entry.split("-")}


def tags(text: str) -> str:
    """Invisible tag characters spelling ``text`` after a black flag."""
    return "\U0001F3F4" + "".join(chr(0xE0000 + ord(c)) for c in text) + "\U000E007F"


def flag_letters(word: str) -> str:
    return "".join(chr(0x1F1E6 + ord(c) - ord("a")) for c in word.lower())


def is_tag(ch: str) -> bool:
    return 0xE0000 <= ord(ch) <= 0xE007F


def is_flag_letter(ch: str) -> bool:
    return 0x1F1E6 <= ord(ch) <= 0x1F1FF


# --- the matcher ------------------------------------------------------------

def test_tag_characters_are_only_accepted_as_the_three_known_flags():
    assert find_emojis(ENGLAND) == [ENGLAND]
    found = find_emojis(tags("sammy lives at 42 wisteria"))
    assert found == ["\U0001F3F4"]  # the plain black flag, and nothing of what followed it
    assert not any(is_tag(c) for e in find_emojis("hi " + tags("gbengx") + " there") for c in e)


def test_flag_letters_must_form_a_real_flag():
    assert find_emojis(flag_letters("np")) == [flag_letters("np")]
    assert find_emojis(flag_letters("zz")) == []  # no such country
    assert find_emojis(flag_letters("q")) == []
    # "jose" happens to be Jordan + Sweden. As flags they are fine on a named
    # card, and with bucket_flags they collapse to one plain flag.
    assert find_emojis(flag_letters("jose"), bucket_flags=True) == [FLAG_BUCKET, FLAG_BUCKET]
    assert find_emojis(ENGLAND, bucket_flags=True) == [FLAG_BUCKET]


@pytest.mark.parametrize(
    "text",
    [
        "ⓐ" + VS + "ⓑ" + VS,  # circled a, b
        "カ" + VS + "タ" + VS,  # katakana
        "あ" + VS,  # hiragana
        "①" + VS,  # circled digit one
        "™" + VS + "©" + VS + "®" + VS,  # trade mark, copyright, registered
        "\U0001F170" + VS + "\U0001F171" + VS + "\U0001F17E" + VS,  # letter buttons A, B, O
        "Ⓜ" + VS + "ℹ" + VS,  # circled M, information i
        "\U0001F520\U0001F524",  # "input latin letters" buttons
        "#" + VS + "⃣" + "*" + VS + "⃣",  # keycaps that are not digits
        "a" + VS + "Z" + VS + "é" + VS,
        "\U0001F3FD",  # a skin tone with nothing to colour
    ],
)
def test_letters_with_an_emoji_mark_are_not_emoji(text):
    assert find_emojis(text) == []


def test_real_emoji_still_count_in_every_spelling():
    assert find_emojis("❤ ❤" + VS) == ["❤" + VS] * 2
    assert find_emojis("3" + VS + "⃣ 3⃣") == ["3" + VS + "⃣"] * 2
    family = "\U0001F468‍\U0001F469‍\U0001F467"
    assert find_emojis(f"x{family}y\U0001F44D\U0001F3FD") == [family, "\U0001F44D\U0001F3FD"]
    assert find_emojis("‼") == [] and find_emojis("‼" + VS) == ["‼" + VS]
    assert find_emojis("plain ascii 123") == []


def test_a_quote_holds_only_what_can_be_seen():
    hidden = "nice " + tags("secret") + "‮ day \U0001F602"
    shown = visible_text(hidden)
    assert shown == "nice \U0001F3F4 day \U0001F602"


# --- the whole tool ---------------------------------------------------------

SCRIPTS = [
    (0x0400, 0x044F), (0x0391, 0x03C9), (0x0905, 0x0939), (0x0627, 0x064A), (0x05D0, 0x05EA),
    (0x4E00, 0x4FFF), (0xAC00, 0xAD00), (0x0E01, 0x0E2E), (0x3041, 0x3096), (0x30A1, 0x30FA),
    (0xFF21, 0xFF5A), (0x24B6, 0x24E9), (0x2460, 0x2473), (0x1D400, 0x1D467), (0x1F130, 0x1F189),
    (0x00C0, 0x00FF), (0x2190, 0x21FF), (0x2600, 0x26FF), (0x1F300, 0x1F5FF),
]


def tricky_text(rng: random.Random) -> str:
    low, high = rng.choice(SCRIPTS)
    word = "".join(chr(rng.randint(low, high)) for _ in range(rng.randint(2, 9)))
    trick = rng.randrange(8)
    if trick == 0:
        return word + " " + tags("".join(rng.choices("abcdefghij 0123", k=12)))
    if trick == 1:
        return flag_letters("".join(rng.choices("abcdefghijklmnopqrstuvwxyz", k=rng.randint(1, 8)))) + word
    if trick == 2:
        return "".join(c + VS for c in word)
    if trick == 3:
        return "".join(c + VS + "⃣" for c in word + "#*7")
    if trick == 4:
        return "‍".join(word) + " \U0001F602"
    if trick == 5:
        return word + "\U0001F3FD" + ENGLAND + flag_letters("jose")
    return word + rng.choice(["", " ❤", " \U0001F525" + VS, " \U0001F44D\U0001F3FD"])


def export_text(seed: int, plain: bool) -> tuple[str, str]:
    """A WhatsApp export full of tricks, or the same chat with every message replaced by "ok"."""
    rng = random.Random(seed)
    t = datetime(2026, 3, 1, 8, 0)
    lines, everything = [], []
    for _ in range(120):
        t += timedelta(minutes=rng.choice([1, 2, 5, 30, 500]))
        text = " ".join(tricky_text(rng) for _ in range(rng.randint(1, 4)))
        everything.append(text)
        lines.append(f"{t:%d/%m/%Y, %H:%M} - {rng.choice(['Ana', 'Bo', 'Cy'])}: {'ok' if plain else text}")
    return "\n".join(lines) + "\n", "".join(everything)


def outputs_of(tmp_path, name: str, raw: str, capsys) -> str:
    folder = tmp_path / name
    folder.mkdir()
    export = folder / "chat.txt"
    export.write_text(raw, encoding="utf-8")
    out = folder / "out"
    capsys.readouterr()
    assert main([str(export), "--anonymize", "--json", "--no-open", "--no-png", "-o", str(out)]) == 0
    terminal = capsys.readouterr().out.replace(str(out), "")
    files = sorted(p for p in out.rglob("*") if p.is_file())
    return terminal + "".join(p.name + p.read_text(encoding="utf-8") for p in files)


@pytest.mark.parametrize("seed", range(8))
def test_anonymized_outputs_hold_no_character_from_the_messages(tmp_path, capsys, seed):
    """Every character in the output is an emoji from the standard set, a digit,
    or something the tool prints for a chat that says nothing but "ok"."""
    raw, typed = export_text(seed, plain=False)
    blank, _ = export_text(seed, plain=True)
    got = outputs_of(tmp_path, "real", raw, capsys)
    own = set(outputs_of(tmp_path, "blank", blank, capsys))

    extra = {c for c in got if not c.isascii()} - own
    assert extra, "the chat has emoji, so some should show"
    assert extra <= RGI_CODE_POINTS, sorted(f"U+{ord(c):04X}" for c in extra - RGI_CODE_POINTS)
    assert not any(is_tag(c) or is_flag_letter(c) for c in got)
    for i, ch in enumerate(got):
        if ch == "⃣":  # a keycap may only sit on a digit
            assert got[i - 1].isdigit() or (got[i - 1] == VS and got[i - 2].isdigit())
    assert set(typed) & {c for c in got if c.isalpha() and not c.isascii()} <= own


def test_jose_in_flag_letters_does_not_reach_the_cards(tmp_path, capsys):
    lines = [f"0{1 + i // 20}/03/2026, 10:{i % 60:02d} - {'Ana' if i % 2 else 'Bo'}: hi {flag_letters('jose')} {tags('sammy lives at 42')}"
             for i in range(40)]
    got = outputs_of(tmp_path, "c", "\n".join(lines) + "\n", capsys)
    assert not any(is_flag_letter(c) or is_tag(c) for c in got)
    stats = json.loads((tmp_path / "c" / "out" / "stats.json").read_text(encoding="utf-8"))
    assert {e["emoji"] for e in stats["top_emojis"]} == {FLAG_BUCKET, "\U0001F3F4"}


# --- size is checked before anything is read --------------------------------

def _chat_lines(n: int) -> str:
    return "".join(f"01/03/2026, 10:{i % 60:02d} - Ana: line {i}\n" for i in range(n))


def test_an_oversized_file_is_refused_without_being_read(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_TOTAL_BYTES", 2000)

    def never(*_a, **_k):
        raise AssertionError("the file was read before its size was checked")

    monkeypatch.setattr(whatsapp, "iter_lines", never)
    plain = tmp_path / "WhatsApp Chat with Ana.txt"
    plain.write_text(_chat_lines(400), encoding="utf-8")
    with pytest.raises(ChatWrappedError, match="more than"):
        load_chat(str(plain))
    zipped = tmp_path / "WhatsApp Chat with Ana.zip"
    with zipfile.ZipFile(zipped, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("_chat.txt", _chat_lines(400))
    with pytest.raises(ChatWrappedError, match="more than"):
        load_chat(str(zipped))


def test_an_oversized_instagram_file_is_refused_by_its_size(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "MAX_TOTAL_BYTES", 2000)
    doc = {"participants": [], "messages": [{"sender_name": "Ana", "timestamp_ms": 1767225600000 + i, "content": "hello there"} for i in range(200)]}
    path = tmp_path / "message_1.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ChatWrappedError, match="more than"):
        load_chat(str(path))


# --- masking ----------------------------------------------------------------

def test_a_number_wrapped_in_direction_marks_is_masked():
    assert masked("‪+1 555 867 5309‬") == "Phone ••09"
    assert masked("⁨+44 7700 900123⁩") == "Phone ••23"
    assert masked("Sam") is None


def test_a_number_inside_a_group_title_is_masked(tmp_path, capsys):
    assert mask_inside("Call +1 (555) 867-5309 now") == "Call ••09 now"
    assert mask_inside("Party 2026") == "Party 2026" and mask_inside("Flat 12, floor 3") == "Flat 12, floor 3"
    assert mask_inside("ask sam@example.com please") == "ask s•••@••• please"
    export = tmp_path / "WhatsApp Chat with Plumber +1 555 867 5309.txt"
    export.write_text(_chat_lines(30).replace("Ana:", "Ana:", 15).replace("Ana: line 2", "Bo: line 2"), encoding="utf-8")
    out = tmp_path / "o"
    assert main([str(export), "--json", "--no-open", "--no-png", "-o", str(out)]) == 0
    everything = capsys.readouterr().out + (out / "story.html").read_text(encoding="utf-8") + (out / "stats.json").read_text(encoding="utf-8")
    assert "867" not in everything and "5309" not in everything
    assert "Plumber" in everything


# --- files the tool cannot account for --------------------------------------

def test_anonymize_refuses_to_save_next_to_an_unknown_stats_file(tmp_path, capsys):
    export = tmp_path / "chat.txt"
    export.write_text(_chat_lines(30).replace("Ana: line 2", "Bo: line 2"), encoding="utf-8")
    out = tmp_path / "out"
    assert main([str(export), "--json", "--no-open", "--no-png", "-o", str(out)]) == 0
    (out / ".chatwrapped-files.json").unlink()  # the user tidied up, but only half
    (out / "story.html").unlink()
    assert "Ana" in (out / "stats.json").read_text(encoding="utf-8")
    capsys.readouterr()

    assert main([str(export), "--anonymize", "--no-open", "--no-png", "-o", str(out)]) == 1
    message = capsys.readouterr().err
    assert "stats.json" in message and "--out" in message
    assert not (out / "story.html").exists(), "nothing should be written after a refusal"

    # asking for a fresh stats.json doesn't help: a file the tool can't account for is never overwritten
    assert main([str(export), "--anonymize", "--json", "--no-open", "--no-png", "-o", str(out)]) == 1
    assert "Ana" in (out / "stats.json").read_text(encoding="utf-8")


def test_anonymize_refuses_next_to_unknown_card_images(tmp_path, capsys):
    export = tmp_path / "chat.txt"
    export.write_text(_chat_lines(30).replace("Ana: line 2", "Bo: line 2"), encoding="utf-8")
    out = tmp_path / "out"
    (out / "cards").mkdir(parents=True)
    (out / "cards" / "02-carry.png").write_bytes(b"an old card")
    (out / "notes.txt").write_text("mine", encoding="utf-8")
    assert main([str(export), "--anonymize", "--no-open", "--no-png", "-o", str(out)]) == 1
    assert "02-carry.png" in capsys.readouterr().err
    assert (out / "cards" / "02-carry.png").read_bytes() == b"an old card"
    # without --anonymize nothing is refused and nothing of the user's is touched
    assert main([str(export), "--no-open", "--no-png", "-o", str(out)]) == 0
    assert (out / "notes.txt").read_text(encoding="utf-8") == "mine"


# --- database errors and the clock ------------------------------------------

def test_a_corrupt_database_is_called_damaged_not_blocked(tmp_path):
    path = tmp_path / "chat.db"
    path.write_bytes(b"SQLite format 3\x00" + bytes(range(256)) * 40)
    with pytest.raises(ChatWrappedError) as err:
        load_chat(str(path))
    assert "Full Disk Access" not in str(err.value)
    assert "damaged" in str(err.value)

    other = tmp_path / "other.db"
    con = sqlite3.connect(other)
    con.execute("CREATE TABLE notes (x)")
    con.commit()
    con.close()
    with pytest.raises(ChatWrappedError, match="not a Messages"):
        load_chat(str(other))


def test_cards_that_report_hours_say_which_clock(tmp_path, capsys):
    out = tmp_path / "o"
    assert main(["--demo", "--json", "--no-open", "--no-png", "-o", str(out)]) == 0
    html = (out / "story.html").read_text(encoding="utf-8")
    assert html.count("by the exporting phone&#x27;s clock") + html.count("by the exporting phone's clock") >= 2

    doc = {"participants": [], "title": "Two", "messages": [
        {"sender_name": "Ana" if i % 2 else "Bo", "timestamp_ms": 1767225600000 + i * 3_600_000, "content": "hello"} for i in range(60)]}
    path = tmp_path / "message_1.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert main([str(path), "--timezone", "Asia/Kathmandu", "--no-open", "--no-png", "-o", str(out)]) == 0
    assert "in Asia/Kathmandu time" in (out / "story.html").read_text(encoding="utf-8")
