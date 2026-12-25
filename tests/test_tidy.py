"""Errors that must not name people, numbers hidden wherever they sit, files
that are only removed when untouched, and signs of life on a long run."""

import json
from datetime import datetime, timedelta

from chatwrapped import progress
from chatwrapped.anonymize import anonymize, mask_contacts, mask_inside, masked
from chatwrapped.cli import main
from chatwrapped.model import Chat, Message
from chatwrapped.outputs import MANIFEST
from chatwrapped.parsers.whatsapp import parse_text
from chatwrapped.textutil import find_emojis

KEY1 = "1\ufe0f\u20e3"
NUMBER = "+977 984-1234567"


def export(tmp_path, name="chat.txt", people=("Zebedee", NUMBER), extra=()):
    t = datetime(2026, 3, 1, 9, 0)
    lines = []
    for i in range(40):
        t += timedelta(minutes=7)
        lines.append(f"{t:%d/%m/%Y, %H:%M} - {people[i % len(people)]}: hello number {i % 5}")
    lines += [f"{t:%d/%m/%Y}, 23:5{i} - {people[0]}: {text}" for i, text in enumerate(extra)]
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run(args, capsys):
    capsys.readouterr()
    code = main([str(a) for a in args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# --- errors -----------------------------------------------------------------

def test_a_mistyped_rename_under_anonymize_names_nobody(tmp_path, capsys):
    chat = export(tmp_path)
    code, out, err = run([chat, "--anonymize", "--rename", "Zebede=Z", "--no-open", "--no-png", "-o", tmp_path / "o"], capsys)
    assert code == 1
    for secret in ("Zebedee", "Zebede", "1234567", "984", "977"):
        assert secret not in out + err
    assert "--anonymize" in err


def test_a_mistyped_rename_masks_numbers(tmp_path, capsys):
    chat = export(tmp_path)
    code, _out, err = run([chat, "--rename", "Zebede=Z", "--no-open", "--no-png", "-o", tmp_path / "o"], capsys)
    assert code == 1 and "Zebedee" in err and "Phone \u2022\u202267" in err
    assert "1234567" not in err and "984" not in err
    code, _out, err = run([chat, "--rename", "Zebede=Z", "--show-numbers", "--no-open", "--no-png", "-o", tmp_path / "o"], capsys)
    assert code == 1 and NUMBER in err


# --- keycaps ----------------------------------------------------------------

def test_keycaps_are_not_counted_under_anonymize(tmp_path, capsys):
    typed = KEY1 + "9\ufe0f\u20e3\U0001F51F \U0001F602"
    assert find_emojis(typed) == [KEY1, "9\ufe0f\u20e3", "\U0001F51F", "\U0001F602"]
    assert find_emojis(typed, bucket_flags=True) == ["\U0001F602"]
    chat = export(tmp_path, people=("Ana", "Bo"), extra=[typed] * 3)
    out = tmp_path / "o"
    code, text, _ = run([chat, "--anonymize", "--json", "--no-open", "--no-png", "-o", out], capsys)
    everything = text + (out / "story.html").read_text(encoding="utf-8") + (out / "stats.json").read_text(encoding="utf-8")
    assert code == 0 and "\u20e3" not in everything and "\U0001F51F" not in everything
    assert "\U0001F602" in everything


# --- numbers, wherever they sit ---------------------------------------------

def test_numbers_are_masked_inside_names_and_titles():
    assert masked("+977_984-1234567") == "Phone \u2022\u202267"
    assert mask_inside("Team9841234567") == "Team\u2022\u202267"
    assert mask_inside("Ram +9779841234567") == "Ram \u2022\u202267"
    assert mask_inside("call (984) 123.45_67 ok") == "call \u2022\u202267 ok"
    assert mask_inside("Room 101, floor 12") == "Room 101, floor 12"
    chat = Chat("Team9841234567", "whatsapp", [Message(datetime(2026, 1, 1), "Ram +9779841234567", "hi")])
    mask_contacts(chat)
    assert chat.title == "Team\u2022\u202267" and chat.participants == ["Ram \u2022\u202267"]


def test_a_number_in_the_file_name_does_not_reach_the_cards(tmp_path, capsys):
    chat = export(tmp_path, name="WhatsApp_Chat_with_+977_984-1234567.txt", people=("Ana", "Ram +9779841234567"))
    out = tmp_path / "o"
    code, text, _ = run([chat, "--json", "--no-open", "--no-png", "-o", out], capsys)
    shown = text.replace(str(out), "") + (out / "story.html").read_text(encoding="utf-8") + (out / "stats.json").read_text(encoding="utf-8")
    assert code == 0
    for digits in ("1234567", "984", "977"):
        assert digits not in shown
    assert "Ram" in shown


def test_a_number_inside_the_quoted_message_is_masked(tmp_path, capsys):
    long = "my new number is 984-123-4567 so please save it " + "and tell everyone " * 10
    chat = export(tmp_path, people=("Ana", "Bo"), extra=[long])
    out = tmp_path / "o"
    code, _, _ = run([chat, "--quote", "--json", "--no-open", "--no-png", "-o", out], capsys)
    quote = json.loads((out / "stats.json").read_text(encoding="utf-8"))["longest_message"]["text"]
    assert code == 0 and "my new number is \u2022\u202267 so please" in quote
    assert "4567" not in (out / "story.html").read_text(encoding="utf-8")
    code, _, _ = run([chat, "--quote", "--show-numbers", "--json", "--no-open", "--no-png", "-o", tmp_path / "o2"], capsys)
    assert "984-123-4567" in (tmp_path / "o2" / "stats.json").read_text(encoding="utf-8")


# --- only untouched files are removed ---------------------------------------

def test_a_file_swapped_in_by_the_user_is_never_removed(tmp_path, capsys):
    chat = export(tmp_path, people=("Ana", "Bo"))
    out = tmp_path / "out"
    assert run([chat, "--json", "--no-open", "--no-png", "-o", out], capsys)[0] == 0
    recorded = json.loads((out / MANIFEST).read_text(encoding="utf-8"))["files"]
    assert set(recorded) == {"story.html", "stats.json"} and all(len(v) == 64 for v in recorded.values())

    (out / "stats.json").write_text('{"mine": true}', encoding="utf-8")  # the user's own file now
    code, _, err = run([chat, "--json", "--no-open", "--no-png", "-o", out], capsys)
    assert code == 1 and "stats.json" in err and "--out" in err
    assert (out / "stats.json").read_text(encoding="utf-8") == '{"mine": true}'

    # without --json nothing would be written there, so the run goes ahead and leaves it be
    assert run([chat, "--no-open", "--no-png", "-o", out], capsys)[0] == 0
    assert (out / "stats.json").read_text(encoding="utf-8") == '{"mine": true}'


def test_an_edited_story_is_not_overwritten_but_an_untouched_one_is_replaced(tmp_path, capsys):
    chat = export(tmp_path, people=("Ana", "Bo"))
    out = tmp_path / "out"
    assert run([chat, "--no-open", "--no-png", "-o", out], capsys)[0] == 0
    assert run([chat, "--no-open", "--no-png", "-o", out], capsys)[0] == 0  # untouched: replaced quietly
    story = out / "story.html"
    story.write_text(story.read_text(encoding="utf-8") + "<!-- my notes -->", encoding="utf-8")
    code, _, err = run([chat, "--no-open", "--no-png", "-o", out], capsys)
    assert code == 1 and "story.html" in err
    assert story.read_text(encoding="utf-8").endswith("<!-- my notes -->")


def test_a_file_that_was_there_first_is_not_overwritten(tmp_path, capsys):
    chat = export(tmp_path, people=("Ana", "Bo"))
    out = tmp_path / "out"
    out.mkdir()
    (out / "story.html").write_text("<p>my own page</p>", encoding="utf-8")
    code, _, err = run([chat, "--no-open", "--no-png", "-o", out], capsys)
    assert code == 1 and "story.html" in err
    assert (out / "story.html").read_text(encoding="utf-8") == "<p>my own page</p>"


# --- long runs --------------------------------------------------------------

def test_a_long_run_says_what_it_is_doing(tmp_path, capsys, monkeypatch):
    chat = export(tmp_path, people=("Ana", "Bo"))
    code, _, err = run([chat, "--no-open", "--no-png", "-o", tmp_path / "quick"], capsys)
    assert code == 0 and "..." not in err, "a quick run stays quiet"
    monkeypatch.setattr(progress, "QUIET_SECONDS", 0.0)
    monkeypatch.setattr(progress, "EVERY_SECONDS", 0.0)
    code, out, err = run([chat, "--no-open", "--no-png", "-o", tmp_path / "slow"], capsys)
    assert code == 0 and "... counting" in err and "sorting out the messages" in err
    assert "..." not in out.replace("Story", ""), "progress goes to the error stream only"


def test_messages_are_kept_small_and_relabelled_in_place():
    message = Message(datetime(2026, 1, 1), "Ana", "hi")
    assert not hasattr(message, "__dict__")
    assert message == Message(datetime(2026, 1, 1), "Ana", "hi")
    chat = parse_text("".join(f"01/03/2026, 10:{i:02d} - {'Ana' if i % 2 else 'Bo'}: hi\n" for i in range(20)))
    assert len({id(m.sender) for m in chat.messages}) == 2, "one copy of each name"
    first = chat.messages[0]
    assert anonymize(chat) is chat and first.sender.startswith("Person ")
