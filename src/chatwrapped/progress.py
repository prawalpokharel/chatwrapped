"""A few words on screen while a big chat is being worked through.

Small chats finish before anything is printed. Past a few seconds the tool
says what it is doing, so a long run doesn't look frozen. Everything goes to
the error stream, which keeps the normal output clean.
"""

from __future__ import annotations

import sys
import time

QUIET_SECONDS = 3.0  # say nothing before this much time has passed
EVERY_SECONDS = 2.0

_started = time.monotonic()
_last = 0.0


def begin() -> None:
    global _started, _last
    _started = time.monotonic()
    _last = 0.0


def tick(message) -> None:
    """Print ``message`` (a string, or a function that makes one) if it is time to."""
    global _last
    now = time.monotonic()
    if now - _started < QUIET_SECONDS or now - _last < EVERY_SECONDS:
        return
    _last = now
    text = message() if callable(message) else message
    print(f"  ... {text}", file=sys.stderr, flush=True)
