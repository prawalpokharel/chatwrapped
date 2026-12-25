"""Hide who is who.

``anonymize`` replaces every name with a neutral label. Hiding names inside
what people wrote cannot be done reliably (nicknames, other alphabets, people
who are mentioned but never speak), so in anonymous mode the rest of the tool
shows nothing taken from message text at all. See ``stats.compute``.

``mask_contacts`` is the everyday default: phone numbers and email addresses
that stand in for a name are shortened so a card never shows a full number.
"""

from __future__ import annotations

import re
import unicodedata

from .model import Chat

_PHONE = re.compile(r"^\+?[\d\s().\-_\u2010-\u2015]{6,24}$")
_PHONE_INSIDE = re.compile(r"\+?\(?\d(?:[\s().\-_\u2010-\u2015]{0,3}\d){6,}")
_EMAIL_INSIDE = re.compile(r"([^@\s])[^@\s]*@[^@\s]+\.[^@\s.,;:!?)]+")
_EMAIL = re.compile(r"^([^@\s])[^@\s]*@[^@\s]+\.[^@\s]+$")


def _label(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return f"Person {letters}"


def anonymize(chat: Chat) -> Chat:
    """Give every sender a label and the chat a neutral title.

    Labels go by message count: the most active person becomes "Person A".
    The chat is changed in place, so a long one is not held in memory twice.
    """
    mapping = {name: _label(i) for i, name in enumerate(chat.participants)}
    _relabel(chat, mapping)
    chat.title = "Our group chat" if len(mapping) > 2 else "Our chat"
    return chat


def _relabel(chat: Chat, mapping: dict[str, str]) -> None:
    if mapping:
        for m in chat.messages:
            if m.sender in mapping:
                m.sender = mapping[m.sender]


def masked(name: str) -> str | None:
    """A short stand-in for a phone number or email address, or None for a real name."""
    name = _plain(name)
    if _PHONE.match(name):
        digits = re.sub(r"\D", "", name)
        if len(digits) >= 7:
            return f"Phone ••{digits[-2:]}"
    email = _EMAIL.match(name)
    if email:
        return f"{email.group(1)}•••@•••"
    return None


def _plain(text: str) -> str:
    """Without invisible characters. Some apps wrap a phone number in direction marks."""
    return "".join(c for c in text if unicodedata.category(c) != "Cf").strip()


def mask_inside(text: str, keep_invisible: bool = False) -> str:
    """Shorten any phone number or email address that appears inside a longer text.

    A number is seven or more digits in a row, with or without spaces, dashes,
    dots, underscores or brackets between them. That also catches a long date
    or an order number. Showing too little is the safer mistake here.
    """

    def phone(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        return f"••{digits[-2:]}" if len(digits) >= 7 else match.group(0)

    text = _PHONE_INSIDE.sub(phone, text if keep_invisible else _plain(text))
    return _EMAIL_INSIDE.sub(lambda m: f"{m.group(1)}•••@•••", text)


def mask_contacts(chat: Chat) -> Chat:
    """Shorten phone numbers and email addresses used as sender names or as the title."""
    mapping: dict[str, str] = {}
    used: dict[str, int] = {}
    for name in chat.participants:
        short = masked(name) or mask_inside(name)
        if short == name:
            continue
        used[short] = used.get(short, 0) + 1
        mapping[name] = short if used[short] == 1 else f"{short} #{used[short]}"
    title = mapping.get(chat.title) or masked(chat.title) or mask_inside(chat.title)
    _relabel(chat, mapping)
    chat.title = title
    return chat


def rename(chat: Chat, pairs: dict[str, str]) -> Chat:
    """Apply ``--rename OLD=NEW`` pairs to sender names."""
    _relabel(chat, pairs)
    return chat
