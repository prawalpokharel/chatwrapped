"""The stats on a fixture small enough to work out by hand (see build_fixtures.py)."""

from pathlib import Path

import pytest

from chatwrapped.anonymize import anonymize
from chatwrapped.cards import build_cards, fmt_duration, fmt_hour
from chatwrapped.model import ChatWrappedError
from chatwrapped.parsers import load_chat
from chatwrapped.stats import compute
from chatwrapped.textutil import find_emojis, find_words

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def chat():
    return load_chat(str(FIX / "whatsapp_android_known.txt"))


@pytest.fixture(scope="module")
def s(chat):
    return compute(chat)


def test_messages_per_person(s):
    assert s["total_messages"] == 12
    assert [(m["name"], m["count"]) for m in s["messages"]] == [("Ana", 5), ("Ben", 4), ("Cy", 3)]
    assert s["messages"][0]["share"] == pytest.approx(5 / 12)
    assert s["first_date"] == "2026-03-01" and s["last_date"] == "2026-03-05"
    assert s["active_days"] == 4


def test_who_texts_first(s):
    assert s["conversations"] == 4
    assert [(r["name"], r["count"]) for r in s["starters"]] == [("Ana", 3), ("Ben", 1)]


def test_median_reply_time(s):
    assert [(r["name"], r["seconds"]) for r in s["reply_median"]] == [("Ben", 120), ("Ana", 210), ("Cy", 9840)]


def test_busiest_day_and_hour(s):
    assert s["busiest_day"] == {"date": "2026-03-01", "count": 6}
    assert s["busiest_hour"] == {"hour": 9, "count": 4}
    assert sum(s["by_hour"]) == 12


def test_longest_streak(s):
    assert s["streak"] == {"days": 3, "from": "2026-03-01", "to": "2026-03-03"}


def test_top_emojis_and_words(s):
    assert [(e["emoji"], e["count"]) for e in s["top_emojis"]] == [("\U0001F602", 4), ("❤️", 1)]
    assert [(w["word"], w["count"]) for w in s["top_words"][:2]] == [("coffee", 3), ("morning", 2)]
    assert s["signature_emoji"]["Ben"] == "\U0001F602"


def test_longest_message(s):
    assert s["longest_message"]["sender"] == "Ben"
    assert s["longest_message"]["words"] == 18


def test_late_night_share(s):
    late = {r["name"]: (r["count"], r["share"]) for r in s["late_night"]}
    assert late["Cy"] == (2, pytest.approx(2 / 3))
    assert late["Ben"] == (1, pytest.approx(1 / 4))
    assert late["Ana"] == (0, 0)
    assert s["late_night"][0]["name"] == "Cy"


def test_silence_and_disappearances(s):
    assert s["longest_silence"] == {"seconds": 172680, "from": "2026-03-03T12:02:00", "to": "2026-03-05T12:00:00"}
    assert [(r["name"], r["seconds"], r["missed"]) for r in s["longest_absence"]] == [
        ("Ana", 172800, 1), ("Ben", 123720, 1), ("Cy", 59040, 2)]


def test_a_tiny_chat_names_no_winners(s):
    """Twelve messages are not enough to crown anybody."""
    assert set(s["awards"].values()) == {None}
    ids = [c.id for c in build_cards(s)]
    assert ids[0] == "intro" and "busiest" in ids and "emoji" in ids
    assert not {"carry", "starter", "reply", "night", "ghost", "awards"} & set(ids)


def test_gap_hours_changes_what_counts_as_a_conversation(chat):
    assert compute(chat, gap_hours=5)["conversations"] == 5


def test_year_filter(chat):
    assert compute(chat, year=2026)["total_messages"] == 12
    with pytest.raises(ChatWrappedError, match="no messages from 2019"):
        compute(chat, year=2019)


@pytest.fixture(scope="module")
def demo_stats(tmp_path_factory):
    from chatwrapped.demo import write_demo_zip

    path = write_demo_zip(tmp_path_factory.mktemp("demo") / "WhatsApp Chat - Pizza Friday Crew.zip")
    return load_chat(str(path))


def test_cards_have_titles_and_answers(demo_stats):
    stats = compute(demo_stats)
    cards = {c.id: c for c in build_cards(stats)}
    assert list(cards)[0] == "intro" and list(cards)[-1] == "awards"
    assert cards["carry"].big == "Maya"
    assert cards["starter"].big == "Priya"
    assert cards["reply"].big == "Dev"
    assert cards["night"].big == "Leo"
    assert cards["essay"].big == "Sam" and cards["essay"].quote == ""
    assert cards["ghost"].big == "Leo"
    assert cards["emoji"].big == "\U0001F602"
    assert cards["words"].big == "\u201cpizza\u201d"
    assert cards["silence"].big == "11 days 15 h"
    assert all(c.kicker and c.title for c in cards.values())
    assert stats["awards"] == {"carry": "Maya", "icebreaker": "Priya", "speed": "Dev", "night_owl": "Leo", "ghost": "Leo"}


def test_anonymize_hides_names_and_everything_people_wrote(demo_stats):
    stats = compute(anonymize(demo_stats), anonymous=True, keep_text=True)
    cards = build_cards(stats)
    blob = repr(stats) + repr([c.to_dict() for c in cards])
    for real in ("Maya", "Dev", "Priya", "Sam", "Leo", "Pizza", "pizza"):
        assert real not in blob
    assert stats["top_words"] == [] and stats["longest_message"]["text"] is None
    assert [m["name"] for m in stats["messages"]] == ["Person A", "Person B", "Person C", "Person D", "Person E"]
    ids = [c.id for c in cards]
    assert "words" not in ids and "emoji" in ids
    assert {c.id: c for c in cards}["essay"].quote == ""


def test_formatting_helpers():
    assert fmt_duration(42) == "42 sec"
    assert fmt_duration(210) == "3 min"
    assert fmt_duration(3 * 3600 + 120) == "3 h 2 min"
    assert fmt_duration(86400) == "1 day"
    assert fmt_duration(11 * 86400 + 15 * 3600) == "11 days 15 h"
    assert [fmt_hour(h) for h in (0, 9, 12, 21)] == ["12 AM", "9 AM", "12 PM", "9 PM"]


def test_emoji_and_word_helpers():
    family = "\U0001F468‍\U0001F469‍\U0001F467"
    assert find_emojis(f"ok {family} \U0001F44D\U0001F3FD \U0001F1F3\U0001F1F5 1️⃣ fine") == [
        family, "\U0001F44D\U0001F3FD", "\U0001F1F3\U0001F1F5", "1️⃣"]
    assert find_emojis("no emoji here: 100% (c) 2026") == []
    assert find_words("The pizza is HERE https://example.com/pizza and it's Pizza time \U0001F355") == ["pizza", "pizza"]
