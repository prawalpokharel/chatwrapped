"""All the numbers behind the cards.

Definitions, so the cards can be trusted:

* A *conversation* starts with any message sent after at least ``gap_hours``
  of silence (default 6). Whoever sends it "texted first".
* A *reply* is the first message from someone after another person's message
  or run of messages. Reply time counts from the first message of that run,
  so sending three texts in a row does not make the other person look faster.
  Replies that arrive after the conversation has gone quiet (``gap_hours``)
  are a new conversation and are left out of reply times.
* *Late night* is midnight up to 5 AM.
* The *longest silence* is the longest stretch with no message from anyone.
* A *disappearance* is the time between two of one person's messages. It only
  counts when the others kept talking meanwhile, so a holiday the whole chat
  took together makes nobody a ghost.

An award names a person only when there is enough to go on and a clear lead.
The thresholds are the constants below. With too little data or a near tie,
the award is left out.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta
from statistics import median

from .model import TEXT, Chat, ChatWrappedError
from .textutil import find_emojis, find_words, visible_text, word_count

LATE_START, LATE_END = 0, 5  # hours, [start, end)

CARRY_MIN_MESSAGES = 20  # in the whole chat
CARRY_MIN_LEAD = 1.05  # the top sender needs 5% more messages than the next
ICEBREAKER_MIN_CONVERSATIONS = 5
ICEBREAKER_MIN_STARTS = 3
ICEBREAKER_MIN_LEAD = 1.2  # and at least 2 more starts than the next person
SPEED_MIN_REPLIES = 10  # per person, to have a reply time at all
SPEED_MIN_LEAD = 0.8  # the fastest median must be at most 80% of the next
NIGHT_MIN_MESSAGES = 20  # per person
NIGHT_MIN_LATE = 5  # late-night messages by the winner
NIGHT_MIN_LEAD = 1.25  # winner's share against the next person's
GHOST_MIN_SECONDS = 3 * 86400
GHOST_MIN_MISSED = 20  # messages the others sent while the person was away
GHOST_MIN_LEAD = 1.1


def compute(
    chat: Chat,
    gap_hours: float = 6.0,
    year: int | None = None,
    anonymous: bool = False,
    keep_text: bool = False,
) -> dict:
    """Work out every stat.

    With ``anonymous`` nothing that comes from the words of a message is
    returned: no top words and no message text. Emoji and numbers remain.
    The text of the longest message is only returned with ``keep_text``.
    """
    msgs = chat.human()
    if year is not None:
        msgs = [m for m in msgs if m.ts.year == year]
        if not msgs:
            years = sorted({m.ts.year for m in chat.human()})
            raise ChatWrappedError(
                f"There are no messages from {year} in this chat. "
                f"It covers {years[0]} to {years[-1]}."
            )
    msgs.sort(key=lambda m: m.ts)
    gap = timedelta(hours=gap_hours)

    counts = Counter(m.sender for m in msgs)
    people = sorted(counts, key=lambda n: (-counts[n], n))
    total = len(msgs)

    # Conversation starters, reply times, silences, disappearances
    starters: Counter = Counter()
    reply_waits: dict[str, list[float]] = defaultdict(list)
    absences: dict[str, dict] = {}
    last_index: dict[str, int] = {}
    silence = None
    prev = None
    run_start = None  # when the previous sender's unanswered run began
    for i, m in enumerate(msgs):
        new_conversation = prev is None or m.ts - prev.ts >= gap
        if new_conversation:
            starters[m.sender] += 1
        if m.sender in last_index:
            before = msgs[last_index[m.sender]]
            away = (m.ts - before.ts).total_seconds()
            if m.sender not in absences or away > absences[m.sender]["seconds"]:
                absences[m.sender] = {
                    "name": m.sender,
                    "seconds": away,
                    "missed": i - last_index[m.sender] - 1,
                    "from": before.ts.isoformat(),
                    "to": m.ts.isoformat(),
                }
        last_index[m.sender] = i
        if prev is not None:
            quiet = (m.ts - prev.ts).total_seconds()
            if silence is None or quiet > silence["seconds"]:
                silence = {"seconds": quiet, "from": prev.ts.isoformat(), "to": m.ts.isoformat()}
            if m.sender != prev.sender and not new_conversation:
                reply_waits[m.sender].append((m.ts - run_start).total_seconds())
        if prev is None or m.sender != prev.sender or new_conversation:
            run_start = m.ts
        prev = m

    reply_median = {p: median(w) for p, w in reply_waits.items()}

    # Busiest day and hour
    per_day = Counter(m.ts.date() for m in msgs)
    busiest_day, busiest_day_count = min(per_day.items(), key=lambda kv: (-kv[1], kv[0]))
    per_hour = Counter(m.ts.hour for m in msgs)
    busiest_hour, busiest_hour_count = min(per_hour.items(), key=lambda kv: (-kv[1], kv[0]))

    # Longest streak of consecutive days with at least one message
    days = sorted(per_day)
    best_len, best_start, best_end = 1, days[0], days[0]
    streak_start = days[0]
    for a, b in zip(days, days[1:]):
        if (b - a).days != 1:
            streak_start = b
        if (b - streak_start).days + 1 > best_len:
            best_len, best_start, best_end = (b - streak_start).days + 1, streak_start, b

    # Emojis, words, longest message, late night
    emojis: Counter = Counter()
    emoji_by_person: dict[str, Counter] = defaultdict(Counter)
    words: Counter = Counter()
    late: Counter = Counter()
    longest = None
    for m in msgs:
        if LATE_START <= m.ts.hour < LATE_END:
            late[m.sender] += 1
        if m.kind != TEXT:
            continue
        found = find_emojis(m.text, bucket_flags=anonymous)
        emojis.update(found)
        emoji_by_person[m.sender].update(found)
        if not anonymous:
            words.update(find_words(m.text))
        n = word_count(m.text)
        if longest is None or n > longest["words"]:
            longest = {
                "sender": m.sender,
                "words": n,
                "characters": len(m.text),
                "text": visible_text(m.text) if keep_text and not anonymous else None,
                "when": m.ts.isoformat(),
            }

    def ranked(counter: Counter, n: int | None = None):
        return sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:n]

    stats = {
        "title": chat.title,
        "source": chat.source,
        "total_messages": total,
        "people": people,
        "first_date": msgs[0].ts.date().isoformat(),
        "last_date": msgs[-1].ts.date().isoformat(),
        "active_days": len(days),
        "messages": [{"name": p, "count": counts[p], "share": counts[p] / total} for p in people],
        "starters": [{"name": p, "count": c} for p, c in ranked(starters)],
        "conversations": sum(starters.values()),
        "reply_median": [
            {"name": p, "seconds": s, "replies": len(reply_waits[p])}
            for p, s in sorted(reply_median.items(), key=lambda kv: (kv[1], kv[0]))
        ],
        "busiest_day": {"date": busiest_day.isoformat(), "count": busiest_day_count},
        "busiest_hour": {"hour": busiest_hour, "count": busiest_hour_count},
        "by_hour": [per_hour.get(h, 0) for h in range(24)],
        "streak": {"days": best_len, "from": best_start.isoformat(), "to": best_end.isoformat()},
        "top_emojis": [{"emoji": e, "count": c} for e, c in ranked(emojis, 8)],
        "signature_emoji": {p: ranked(c, 1)[0][0] for p, c in emoji_by_person.items() if c},
        "top_words": [{"word": w, "count": c} for w, c in ranked(words, 10)],
        "longest_message": longest,
        "late_night": sorted(
            ({"name": p, "count": late[p], "messages": counts[p], "share": late[p] / counts[p]} for p in people),
            key=lambda r: (-r["share"], r["name"]),
        ),
        "late_night_total_share": sum(late.values()) / total,
        "longest_silence": silence,
        "longest_absence": sorted(absences.values(), key=lambda r: (-r["seconds"], r["name"])),
        "gap_hours": gap_hours,
        "spans_years": msgs[0].ts.year != msgs[-1].ts.year,
    }
    stats["awards"] = _awards(stats)
    return stats


def _awards(s: dict) -> dict:
    """Who, if anyone, has clearly earned each title. None means no clear winner."""
    awards = dict.fromkeys(("carry", "icebreaker", "speed", "night_owl", "ghost"))

    ranked = s["messages"]
    if len(ranked) > 1 and s["total_messages"] >= CARRY_MIN_MESSAGES:
        if ranked[0]["count"] >= ranked[1]["count"] * CARRY_MIN_LEAD:
            awards["carry"] = ranked[0]["name"]

    starts = s["starters"]
    if len(s["people"]) > 1 and s["conversations"] >= ICEBREAKER_MIN_CONVERSATIONS and starts:
        first = starts[0]["count"]
        second = starts[1]["count"] if len(starts) > 1 else 0
        if first >= ICEBREAKER_MIN_STARTS and first >= second * ICEBREAKER_MIN_LEAD and first - second >= 2:
            awards["icebreaker"] = starts[0]["name"]

    timed = [r for r in s["reply_median"] if r["replies"] >= SPEED_MIN_REPLIES]
    if len(timed) >= 2 and timed[0]["seconds"] <= timed[1]["seconds"] * SPEED_MIN_LEAD:
        awards["speed"] = timed[0]["name"]

    owls = [r for r in s["late_night"] if r["messages"] >= NIGHT_MIN_MESSAGES]
    if len(owls) >= 2 and owls[0]["count"] >= NIGHT_MIN_LATE:
        if owls[0]["share"] >= owls[1]["share"] * NIGHT_MIN_LEAD:
            awards["night_owl"] = owls[0]["name"]

    gone = ghosts(s)
    if gone and (len(gone) == 1 or gone[0]["seconds"] >= gone[1]["seconds"] * GHOST_MIN_LEAD):
        awards["ghost"] = gone[0]["name"]
    return awards


def ghosts(s: dict) -> list[dict]:
    """Disappearances long enough, and lonely enough, to count."""
    return [
        r for r in s["longest_absence"]
        if r["seconds"] >= GHOST_MIN_SECONDS and r["missed"] >= GHOST_MIN_MISSED
    ]
