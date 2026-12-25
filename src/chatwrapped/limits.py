"""Size limits that keep a huge or hostile file from freezing the computer."""

from __future__ import annotations

from .model import ChatWrappedError
from .progress import tick

MAX_TOTAL_BYTES = 150 * 1024 * 1024  # of chat text, after unzipping
MAX_LINE_BYTES = 100_000  # a WhatsApp message tops out near 65,000 characters


def too_big(name: str) -> ChatWrappedError:
    return ChatWrappedError(
        f"'{name}' holds more than {MAX_TOTAL_BYTES // (1024 * 1024)} MB of chat text, which is more than "
        "I can go through.\nA real chat export is far smaller than that, so the file may be damaged. "
        "Export the chat again without media and try the new file."
    )


def check_size(size: int, name: str) -> None:
    """Refuse by the size a file or zip entry declares, before reading any of it."""
    if size > MAX_TOTAL_BYTES:
        raise too_big(name)


def read_limited(handle, name: str) -> bytes:
    """Read a whole file, refusing to go past the size limit."""
    data = handle.read(MAX_TOTAL_BYTES + 1)
    if len(data) > MAX_TOTAL_BYTES:
        raise too_big(name)
    return data


def iter_lines(handle, name: str):
    """Yield text lines from a binary file one at a time.

    Lines longer than ``MAX_LINE_BYTES`` are cut there and the rest of the
    line is skipped, and reading stops with a clear error past the total limit.
    """
    total = count = 0
    first = True
    skipping = False
    while True:
        chunk = handle.readline(MAX_LINE_BYTES)
        if not chunk:
            return
        total += len(chunk)
        count += 1
        if not count % 20_000:
            tick(lambda: f"reading the chat, {total // (1024 * 1024)} MB so far")
        if total > MAX_TOTAL_BYTES:
            raise too_big(name)
        ended = chunk.endswith(b"\n")
        if skipping:
            skipping = not ended
            continue
        skipping = not ended and len(chunk) >= MAX_LINE_BYTES
        text = chunk.decode("utf-8", errors="replace")
        if first:
            text = text.lstrip("﻿")
            first = False
        yield text.rstrip("\r\n")
