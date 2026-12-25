"""Build a made-up group chat, so anyone can try the tool before exporting their own.

Every name and message here is invented. The output is a WhatsApp-style
export (.zip with ``_chat.txt`` inside), written with a fixed random seed so
it comes out the same every time.
"""

from __future__ import annotations

import random
import sys
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

TITLE = "Pizza Friday Crew"

# name: (how chatty, how often they start, typical reply seconds, night-owl factor)
PEOPLE = {
    "Maya": (34, 18, 70, 0.4),
    "Dev": (22, 14, 22, 0.6),
    "Priya": (18, 40, 95, 0.2),
    "Sam": (15, 16, 240, 0.8),
    "Leo": (11, 12, 900, 6.0),
}

LINES = [
    "pizza friday is ON \U0001F355", "who's bringing the pizza this time", "literally cannot wait",
    "omg stop \U0001F602", "no way \U0001F602\U0001F602", "that is so real \U0001F480", "I'm crying \U0001F62D",
    "ok but where are we meeting", "running late, save me a slice", "be there in ten",
    "did anyone book the table", "literally just woke up", "same honestly", "bro what \U0001F480",
    "we need a group trip", "tickets drop saturday \U0001F525", "send the playlist", "this playlist slaps \U0001F525",
    "who took my charger", "movie night at mine?", "pizza again? yes. always.", "I vote tacos",
    "tacos are not pizza \U0001F602", "can someone call me", "check the photo I sent", "legend \U0001F64C",
    "good morning crew ☀️", "goodnight everyone ❤️", "happy birthday!! \U0001F389\U0001F389",
    "exam went terribly \U0001F62D", "literally the best night", "who's driving", "I'll drive",
    "love this group ❤️", "ok that was hilarious \U0001F602", "plot twist \U0001F440", "wait what happened",
    "tell me everything", "screenshot or it didn't happen", "pizza emergency \U0001F355\U0001F355",
    "weekend plans anyone?", "beach on sunday?", "count me in \U0001F64C", "can't, working \U0001F62D",
    "the wifi here is tragic", "new episode tonight \U0001F440", "no spoilers please", "dead \U0001F480\U0001F480",
]
LATE_LINES = [
    "anyone awake", "can't sleep \U0001F440", "why am I still up", "3am thoughts: pizza \U0001F355",
    "ok goodnight for real", "this song at night though \U0001F525",
]
ESSAY = (
    "Okay I have been thinking about this all week and I need everyone to hear me out before you say no. "
    "We keep saying we will do a proper group trip and every single time it falls apart because nobody "
    "wants to pick a date, so I made a plan. We leave on the Friday after exams, take the early train, "
    "split one big apartment near the water, and cook together on the first night so we save money for "
    "the boat day. I already checked prices and if all five of us commit by Sunday it is honestly cheaper "
    "than two normal weekends out. I will handle bookings, Dev handles the playlist, Priya handles food, "
    "Maya handles photos and Leo just has to show up on time for once in his life. Please say yes."
)


def generate(seed: int = 7) -> str:
    """Return the chat as WhatsApp iOS-style export text."""
    rng = random.Random(seed)
    names = list(PEOPLE)
    out: list[tuple[datetime, str, str]] = []

    def pick(index: int, late: bool = False, exclude: str | None = None) -> str:
        pool = [n for n in names if n != exclude]
        weights = [PEOPLE[n][index] * (PEOPLE[n][3] if late else 1) for n in pool]
        return rng.choices(pool, weights)[0]

    def session(start: datetime, size: int, late: bool = False):
        t, sender = start, pick(1, late)
        for _ in range(size):
            pool = LATE_LINES + LINES[:12] if late else LINES
            text = rng.choice(pool)
            if rng.random() < 0.06:
                text = "‎image omitted"
            out.append((t, sender, text))
            if rng.random() < 0.3:  # same person sends a follow-up
                t += timedelta(seconds=rng.randint(4, 40))
            else:
                sender = pick(0, late, exclude=sender)
                t += timedelta(seconds=max(3, int(rng.expovariate(1 / PEOPLE[sender][2]))))

    day = datetime(2026, 1, 1)
    while day <= datetime(2026, 11, 30):
        silent = datetime(2026, 8, 9) <= day <= datetime(2026, 8, 19)
        streak = datetime(2026, 2, 10) <= day <= datetime(2026, 5, 3)
        if not silent and (streak or rng.random() < 0.72):
            for _ in range(rng.choice([1, 1, 2, 2, 3])):
                hour = rng.choices(range(7, 24), [1, 2, 2, 2, 2, 3, 4, 3, 3, 3, 4, 5, 7, 9, 10, 7, 4])[0]
                session(day.replace(hour=hour, minute=rng.randint(0, 59), second=rng.randint(0, 59)),
                        rng.randint(3, 16))
            if rng.random() < 0.16:
                session(day.replace(hour=rng.choice([0, 1, 1, 2, 3]), minute=rng.randint(0, 59)),
                        rng.randint(3, 9), late=True)
        day += timedelta(days=1)

    # the day concert tickets dropped
    chaos = datetime(2026, 6, 13, 9, 58)
    for burst in range(9):
        session(chaos + timedelta(hours=burst * 1.4, minutes=rng.randint(0, 20)), rng.randint(24, 40))
    # Leo drops off the face of the earth for a month
    out = [r for r in out if not (r[1] == "Leo" and datetime(2026, 7, 18) <= r[0] < datetime(2026, 8, 20))]
    # one very long message, and one message left hanging across the August silence
    out.append((datetime(2026, 5, 22, 19, 4, 11), "Sam", ESSAY))
    out.append((datetime(2026, 8, 8, 22, 15, 3), "Maya", "so are we still doing pizza friday or not"))
    out.append((datetime(2026, 8, 20, 13, 41, 50), "Leo", "sorry just saw this \U0001F602 yes pizza"))

    out.sort(key=lambda row: row[0])
    first = out[0][0] - timedelta(minutes=2)
    lines = [
        f"[{_stamp(first)}] {TITLE}: ‎Messages and calls are end-to-end encrypted. "
        "Only people in this chat can read, listen to, or share them.",
        f"[{_stamp(first)}] Maya: ‎Maya created group “{TITLE}”",
    ]
    lines += [f"[{_stamp(t)}] {sender}: {text}" for t, sender, text in out]
    return "\n".join(lines) + "\n"


def _stamp(t: datetime) -> str:
    hour = t.hour % 12 or 12
    return f"{t.month}/{t.day}/{t.year % 100:02d}, {hour}:{t.minute:02d}:{t.second:02d} {'AM' if t.hour < 12 else 'PM'}"


def write_demo_zip(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo("_chat.txt", date_time=(2026, 12, 1, 12, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        zf.writestr(info, generate())
    return path


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else f"WhatsApp Chat - {TITLE}.zip")
    print(write_demo_zip(target))
