"""--anonymize must not let a name, a number or anything people wrote reach any output.

Chats are generated from a pool of awkward names (short, accented, non-Latin,
phone numbers, people who never speak) and messages that mention them in every
form a real chat would. Then every byte the tool writes is searched.
"""

import json
import random
import re
from datetime import datetime, timedelta

import pytest
from PIL import Image

from chatwrapped.cli import main
from chatwrapped.outputs import MANIFEST
from chatwrapped.textutil import strip_emojis

SPEAKERS = [
    "Sam", "José", "Leo", "Ben", "Björk Guðmundsdóttir", "Nguyễn Văn An", "Jürgen Müller",
    "İpek", "Zelda Fitzgerald", "小明", "محمد", "सीता शर्मा",
    "+1 555 867 5309", "+44 7700 900123",
]
SILENT = ["Bartholomew Lurker", "Xanthippe Quill"]
MENTIONS = [
    "jose", "sammy", "sams", "Sam's", "leooo", "benny", "bjork", "nguyen", "muller", "ipek", "zeeelda", "zel",
    "والمحمد", "小明你在哪里", "lurker", "bartholomew", "quill",
]
NONSENSE = ["qorvex", "blimtra", "zuvvok", "trenqua", "phlorgi", "wixobur", "8675309", "4915112345678"]
EMOJI = ["\U0001F602", "\U0001F525", "❤️", "\U0001F44D\U0001F3FD"]
TITLE = "Xanthippe's Birthday 2031"


def make_chat(seed: int) -> tuple[str, list[str]]:
    """A WhatsApp export (Android style) and the list of message texts in it."""
    rng = random.Random(seed)
    people = rng.sample(SPEAKERS, rng.randint(2, 6))
    t = datetime(2026, 1, 5, 9, 0)
    lines = [f"{t:%d/%m/%Y, %H:%M} - Messages and calls are end-to-end encrypted. Tap to learn more."]
    texts = []
    for i in range(rng.randint(90, 160)):
        t += timedelta(minutes=rng.choice([1, 1, 2, 3, 7, 45, 400, 1700]))
        if i % 29 == 5:
            lines.append(f"{t:%d/%m/%Y, %H:%M} - {people[0]} added {rng.choice(SILENT)}")
            continue
        words = rng.choices(MENTIONS + NONSENSE + people + SILENT, k=rng.randint(1, 6))
        if i == 40:  # one long message, the kind that used to be quoted on a card
            words = rng.choices(MENTIONS + NONSENSE + SILENT, k=30)
        text = " ".join(words) + rng.choice(["", " " + rng.choice(EMOJI)])
        texts.append(text)
        lines.append(f"{t:%d/%m/%Y, %H:%M} - {rng.choice(people)}: {text}")
    return "\n".join(lines) + "\n", texts


def forbidden(texts: list[str]) -> tuple[set[str], set[str]]:
    """(substrings, whole words) that must not appear anywhere."""
    substrings, words = set(), set()
    sources = SPEAKERS + SILENT + MENTIONS + NONSENSE + [TITLE]
    for source in sources:
        for token in re.findall(r"[^\W_]+", source.casefold()):
            if len(token) >= 4 or not token.isascii():
                substrings.add(token)
            elif len(token) == 3:
                words.add(token)
    for text in texts:
        plain = strip_emojis(text.casefold()).split()
        for word in plain:  # every 4-character slice of every word anyone wrote
            substrings.update(word[i : i + 4] for i in range(len(word) - 3))
        substrings.update(f"{a} {b}" for a, b in zip(plain, plain[1:]))  # and every pair of words
    return substrings, words


@pytest.mark.parametrize("seed", range(6))
def test_anonymize_leaks_nothing(seed, tmp_path, capsys):
    raw, texts = make_chat(seed)
    export = tmp_path / f"WhatsApp Chat with {TITLE}.txt"
    export.write_text(raw, encoding="utf-8")
    out = tmp_path / "share"
    assert main([str(export), "--anonymize", "--json", "--quote", "--no-open", "-o", str(out)]) == 0
    captured = capsys.readouterr()

    substrings, words = forbidden(texts)
    assert len(substrings) > 200

    files = sorted(p for p in out.rglob("*") if p.is_file())
    assert {p.name for p in files} >= {"story.html", "stats.json", MANIFEST}
    readable = {"terminal": captured.out + captured.err, "file names": " ".join(str(p.relative_to(out)) for p in files)}
    for path in files:
        if path.suffix == ".png":
            data = path.read_bytes()
            for token in substrings:
                raw_token = token.encode("utf-8")
                assert len(raw_token) < 6 or raw_token not in data, f"{token!r} found in {path.name}"
            with Image.open(path) as im:
                assert not getattr(im, "text", {}), f"{path.name} carries text metadata"
        else:
            readable[path.name] = path.read_text(encoding="utf-8")

    for where, content in readable.items():
        if where == "terminal":  # the terminal names the output folder, which the user chose
            content = content.replace(str(out), "")
        folded = content.casefold()
        for token in substrings:
            assert token not in folded, f"{token!r} leaked into {where}"
        for token in words:
            assert not re.search(rf"(?<![^\W_]){re.escape(token)}(?![^\W_])", folded), f"{token!r} leaked into {where}"

    stats = json.loads(readable["stats.json"])
    assert stats["top_words"] == [] and stats["longest_message"]["text"] is None
    assert all(re.fullmatch(r"Person [A-Z]+", name) for name in stats["people"])
    assert stats["title"] in ("Our chat", "Our group chat")


def test_the_same_chat_without_anonymize_does_show_names(tmp_path, capsys):
    """Guards the test above: if nothing ever showed, it would prove nothing."""
    raw, _texts = make_chat(0)
    export = tmp_path / f"WhatsApp Chat with {TITLE}.txt"
    export.write_text(raw, encoding="utf-8")
    assert main([str(export), "--json", "--no-open", "--no-png", "-o", str(tmp_path / "o")]) == 0
    html = (tmp_path / "o" / "story.html").read_text(encoding="utf-8")
    stats = json.loads((tmp_path / "o" / "stats.json").read_text(encoding="utf-8"))
    assert "Birthday" in html
    assert set(stats["people"]) <= set(SPEAKERS) | {"Phone \u2022\u202209", "Phone \u2022\u202223"}
    assert stats["top_words"], "word stats should exist when not anonymous"


# --- stale files ------------------------------------------------------------

def test_an_earlier_runs_files_are_removed(tmp_path, capsys):
    raw, _ = make_chat(1)
    export = tmp_path / "chat.txt"
    export.write_text(raw, encoding="utf-8")
    out = tmp_path / "out"
    assert main([str(export), "--json", "--quote", "--no-open", "-o", str(out)]) == 0
    assert (out / "stats.json").exists()
    first_cards = {p.name for p in (out / "cards").iterdir()}
    (out / "my-notes.txt").write_text("mine")  # not the tool's file
    (out / "cards" / "99-holiday.png").write_bytes(b"mine too")

    assert main([str(export), "--anonymize", "--no-open", "-o", str(out)]) == 0
    assert not (out / "stats.json").exists(), "old stats.json with real names was left behind"
    assert (out / "my-notes.txt").read_text() == "mine"
    assert (out / "cards" / "99-holiday.png").read_bytes() == b"mine too"
    now = {p.name for p in (out / "cards").iterdir()} - {"99-holiday.png"}
    assert "08-words.png" not in now and not any("words" in n for n in now)
    assert first_cards != now
    listed = json.loads((out / MANIFEST).read_text())["files"]
    assert sorted(listed) == sorted(["story.html"] + [f"cards/{n}" for n in now])

    assert main([str(export), "--anonymize", "--no-open", "--no-png", "-o", str(out)]) == 0
    assert not any(n != "99-holiday.png" for n in (p.name for p in (out / "cards").iterdir()))


def test_outputs_from_a_version_without_a_manifest_are_recognised(tmp_path):
    raw, _ = make_chat(2)
    export = tmp_path / "chat.txt"
    export.write_text(raw, encoding="utf-8")
    out = tmp_path / "out"
    assert main([str(export), "--json", "--no-open", "--no-png", "-o", str(out)]) == 0
    (out / MANIFEST).unlink()  # what an older version left behind
    assert main([str(export), "--anonymize", "--no-open", "--no-png", "-o", str(out)]) == 0
    assert not (out / "stats.json").exists()


def test_a_manifest_cannot_point_outside_the_folder(tmp_path):
    raw, _ = make_chat(3)
    export = tmp_path / "chat.txt"
    export.write_text(raw, encoding="utf-8")
    precious = tmp_path / "precious.txt"
    precious.write_text("keep")
    out = tmp_path / "out"
    out.mkdir()
    (out / MANIFEST).write_text(json.dumps({"files": ["../precious.txt", str(precious)]}))
    assert main([str(export), "--no-open", "--no-png", "-o", str(out)]) == 0
    assert precious.read_text() == "keep"
