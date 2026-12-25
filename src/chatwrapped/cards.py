"""Turn the stats into a list of story cards.

The HTML story and the PNG renderer both draw from this one list, so the two
always say the same thing.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date

from .stats import CARRY_MIN_MESSAGES, NIGHT_MIN_MESSAGES, SPEED_MIN_REPLIES, ghosts


@dataclass
class Row:
    label: str
    value: str
    frac: float | None = None  # 0..1 bar length, None for no bar


@dataclass
class Card:
    id: str
    kicker: str
    title: str
    big: str = ""
    sub: str = ""
    rows: list[Row] = field(default_factory=list)
    quote: str = ""
    theme: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


# (top colour, bottom colour, accent) per theme
THEMES = [
    ("#3b0a8f", "#0b0221", "#c6ff3d"),
    ("#ff3d77", "#5b0a3c", "#ffe14d"),
    ("#0c5c4c", "#03201c", "#7dffb2"),
    ("#1437c8", "#050a3a", "#ff9bd2"),
    ("#ff6a1f", "#6b1205", "#fff3c4"),
    ("#111111", "#2b1055", "#ff5ea8"),
    ("#00707a", "#04162e", "#ffd84d"),
]


def fmt_int(n: int) -> str:
    return f"{n:,}"


def fmt_pct(x: float) -> str:
    pct = x * 100
    if 0 < pct < 1:
        return "<1%"
    return f"{pct:.0f}%"


def fmt_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} sec"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"
    days, hours = divmod(hours, 24)
    unit = "day" if days == 1 else "days"
    return f"{days} {unit} {hours} h" if hours else f"{days} {unit}"


def fmt_hour(hour: int) -> str:
    return f"{hour % 12 or 12} {'AM' if hour < 12 else 'PM'}"


def fmt_date(iso: str, with_year: bool = False) -> str:
    d = date.fromisoformat(iso[:10])
    text = f"{d.strftime('%b')} {d.day}"
    return f"{text}, {d.year}" if with_year else text


def _plural(n: int, word: str) -> str:
    return f"{fmt_int(n)} {word}" if n == 1 else f"{fmt_int(n)} {word}s"


def _bars(items, label, value, amount, limit: int = 6) -> list[Row]:
    items = list(items)[:limit]
    top = max((amount(i) for i in items), default=0) or 1
    return [Row(label(i), value(i), amount(i) / top) for i in items]


def build_cards(s: dict) -> list[Card]:
    """Build the story. A card that names a person appears only when the
    stats found a clear winner (see ``stats._awards``)."""
    cards: list[Card] = []
    group = len(s["people"]) > 2
    won = s["awards"]
    trophies: list[Row] = []
    clock = f", {s['clock']}" if s.get("clock") else ""  # which clock the hours are read on

    def add(card: Card):
        card.theme = len(cards) % len(THEMES)
        cards.append(card)

    same_year = not s["spans_years"]
    span = f"{fmt_date(s['first_date'], not same_year)} – {fmt_date(s['last_date'], True)}"
    add(
        Card(
            "intro",
            "Chat Wrapped",
            s["title"],
            fmt_int(s["total_messages"]),
            f"{'message' if s['total_messages'] == 1 else 'messages'} from "
            f"{_plural(len(s['people']), 'person').replace('persons', 'people')} "
            f"on {_plural(s['active_days'], 'different day')}.\n{span}",
        )
    )

    ranked = s["messages"]
    bars = _bars(ranked, lambda m: m["name"], lambda m: fmt_int(m["count"]), lambda m: m["count"])
    if won["carry"]:
        top = ranked[0]
        tail = "The rest of you: step it up." if group else "Somebody had to."
        add(Card("carry", "The Carry", "Who actually carries this chat?", top["name"],
                 f"sent {fmt_pct(top['share'])} of every message. {tail}", bars))
        trophies.append(Row("\U0001F3CB️ The Carry", top["name"]))
    elif len(ranked) > 1 and s["total_messages"] >= CARRY_MIN_MESSAGES:
        add(Card("carry", "The Carry", "Who actually carries this chat?", "It's a tie",
                 f"{ranked[0]['name']} and {ranked[1]['name']} sent almost the same number of messages. "
                 "Too close to call.", bars))

    if won["icebreaker"]:
        st = s["starters"][0]
        add(
            Card(
                "starter",
                "The Icebreaker",
                "Who always texts first?",
                st["name"],
                f"started {fmt_int(st['count'])} of {fmt_int(s['conversations'])} conversations. "
                "Without them: silence.",
                _bars(s["starters"], lambda m: m["name"], lambda m: fmt_int(m["count"]), lambda m: m["count"]),
            )
        )
        trophies.append(Row("\U0001F9CA The Icebreaker", st["name"]))

    if won["speed"]:
        timed = [r for r in s["reply_median"] if r["replies"] >= SPEED_MIN_REPLIES]
        fast, slow = timed[0], timed[-1]
        sub = (f"usually replies within {fmt_duration(fast['seconds'])} "
               f"(the middle of {fmt_int(fast['replies'])} replies).")
        if slow["seconds"] >= fast["seconds"] * 2:
            sub += f" {slow['name']} takes {fmt_duration(slow['seconds'])}."
        slowest = slow["seconds"] or 1
        add(
            Card(
                "reply",
                "Speed Demon",
                "Who replies the fastest?",
                fast["name"],
                sub,
                [Row(r["name"], fmt_duration(r["seconds"]), max(r["seconds"] / slowest, 0.02)) for r in timed[:6]],
            )
        )
        trophies.append(Row("⚡ Speed Demon", fast["name"]))

    hours = s["by_hour"]
    total = sum(hours) or 1
    parts = [
        ("Morning  5 AM–noon", sum(hours[5:12])),
        ("Afternoon  noon–5 PM", sum(hours[12:17])),
        ("Evening  5 PM–midnight", sum(hours[17:24])),
        ("Late night  midnight–5 AM", sum(hours[0:5])),
    ]
    peak = max(p[1] for p in parts) or 1
    add(
        Card(
            "busiest",
            "Peak Chaos",
            "The day this chat lost its mind",
            fmt_date(s["busiest_day"]["date"], not same_year),
            f"{_plural(s['busiest_day']['count'], 'message')} in a single day. "
            f"Rush hour is {fmt_hour(s['busiest_hour']['hour'])}{clock}.",
            [Row(name, fmt_pct(n / total), n / peak) for name, n in parts],
        )
    )

    if s["streak"]["days"] >= 2:
        add(
            Card(
                "streak",
                "Unbreakable",
                "Longest streak without a silent day",
                _plural(s["streak"]["days"], "day"),
                f"in a row, {fmt_date(s['streak']['from'], not same_year)} to "
                f"{fmt_date(s['streak']['to'], True)}. Not one day off.",
            )
        )

    if s["top_emojis"]:
        e = s["top_emojis"][0]
        add(
            Card(
                "emoji",
                "Love Language",
                "This chat speaks fluent emoji",
                e["emoji"],
                f"used {_plural(e['count'], 'time')}. It says everything.",
                _bars(s["top_emojis"], lambda m: m["emoji"], lambda m: fmt_int(m["count"]), lambda m: m["count"], 5),
            )
        )

    if s["top_words"] and s["top_words"][0]["count"] >= 3:
        w = s["top_words"][0]
        add(
            Card(
                "words",
                "Say It Again",
                "The word you can't stop typing",
                f"“{w['word']}”",
                f"typed {_plural(w['count'], 'time')}.",
                _bars(s["top_words"], lambda m: m["word"], lambda m: fmt_int(m["count"]), lambda m: m["count"], 6),
            )
        )

    lm = s["longest_message"]
    if lm and lm["words"] >= 15:
        excerpt = ""
        if lm.get("text"):  # only present when the user asked for the quote
            flat = " ".join(lm["text"].split())
            excerpt = flat if len(flat) <= 150 else flat[:147].rsplit(" ", 1)[0] + "…"
        add(
            Card(
                "essay",
                "The Essay",
                "The longest message in this chat",
                lm["sender"],
                f"dropped {fmt_int(lm['words'])} words in one message on "
                f"{fmt_date(lm['when'], not same_year)}. Nobody asked. Everybody read it.",
                quote=excerpt,
            )
        )
        trophies.append(Row("\U0001F4DC The Essayist", lm["sender"]))

    if won["night_owl"]:
        owls = [r for r in s["late_night"] if r["messages"] >= NIGHT_MIN_MESSAGES]
        owl = owls[0]
        add(
            Card(
                "night",
                "Night Owl",
                "Who's up when they shouldn't be?",
                owl["name"],
                f"sends {fmt_pct(owl['share'])} of their messages between midnight and 5 AM "
                f"({fmt_int(owl['count'])} of {fmt_int(owl['messages'])}{clock}). Go to sleep.",
                _bars(owls, lambda m: m["name"], lambda m: fmt_pct(m["share"]), lambda m: m["share"]),
            )
        )
        trophies.append(Row("\U0001F989 Night Owl", owl["name"]))

    quiet = s["longest_silence"]
    if quiet and quiet["seconds"] >= 86400:
        add(
            Card(
                "silence",
                "Radio Silence",
                "The longest this chat went quiet",
                fmt_duration(quiet["seconds"]),
                f"Not one message from anyone between {fmt_date(quiet['from'], not same_year)} "
                f"and {fmt_date(quiet['to'], not same_year)}.",
            )
        )

    if won["ghost"]:
        gone = ghosts(s)
        g = gone[0]
        add(
            Card(
                "ghost",
                "The Ghost",
                "Who vanishes while the chat goes on?",
                g["name"],
                f"said nothing for {fmt_duration(g['seconds'])}, from {fmt_date(g['from'], not same_year)} to "
                f"{fmt_date(g['to'], not same_year)}, while {_plural(g['missed'], 'message')} went by.",
                _bars(gone, lambda m: m["name"], lambda m: fmt_duration(m["seconds"]), lambda m: m["seconds"], 5),
            )
        )
        trophies.append(Row("\U0001F47B The Ghost", g["name"]))

    if len(trophies) >= 2:
        add(
            Card(
                "awards",
                "The Awards",
                "And the trophies go to…",
                rows=trophies,
                sub="Counted on my own device with chatwrapped. Nothing was uploaded.",
            )
        )
    return cards
