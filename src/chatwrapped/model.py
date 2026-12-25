"""The small data model every parser produces and every stat consumes."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

TEXT = "text"
MEDIA = "media"
SYSTEM = "system"


class ChatWrappedError(Exception):
    """An error whose message is safe and friendly enough to show as-is."""


class Message:
    """One line of a chat. Kept small on purpose: a long chat holds millions."""

    __slots__ = ("ts", "sender", "text", "kind")

    def __init__(self, ts: datetime, sender: str | None, text: str, kind: str = TEXT):
        self.ts = ts  # naive, in the chat's local time
        self.sender = sender  # None for system messages
        self.text = text
        self.kind = kind

    def _key(self):
        return (self.ts, self.sender, self.text, self.kind)

    def __eq__(self, other):
        return isinstance(other, Message) and self._key() == other._key()

    def __hash__(self):
        return hash(self._key())

    def __repr__(self):
        return f"Message({self.ts!r}, {self.sender!r}, {self.text!r}, {self.kind!r})"


@dataclass
class Chat:
    title: str
    source: str  # "whatsapp", "instagram", "imessage"
    messages: list[Message] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # things worth telling the user

    def human(self) -> list[Message]:
        """Messages written by people (text and media), oldest first."""
        return [m for m in self.messages if m.kind != SYSTEM and m.sender]

    @property
    def participants(self) -> list[str]:
        seen: dict[str, int] = {}
        for m in self.human():
            seen[m.sender] = seen.get(m.sender, 0) + 1
        return sorted(seen, key=lambda n: (-seen[n], n))
