"""Emoji and word helpers. No dependencies, no downloads."""

from __future__ import annotations

import re
import unicodedata

from ._emoji_data import SEQUENCES

_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_WORD_RE = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
_VS = "\ufe0f"  # the invisible "show as emoji" character
FLAG_BUCKET = "\U0001F3F3\ufe0f"  # stands for "some flag" where the exact flags must not be shown


def _build():
    """Every accepted spelling of every emoji, mapped to its standard spelling.

    Nothing outside this table counts as an emoji: no ranges, no patterns.
    People type many emoji without the invisible U+FE0F, so those spellings
    are accepted too, except for lone symbols below U+2600 (arrows, the
    double exclamation mark), which are ordinary text unless U+FE0F follows.
    """
    canon: dict[str, str] = {}
    for entry in SEQUENCES.split():
        full = "".join(chr(int(code, 16)) for code in entry.split("-"))
        canon[full] = full
        spots = [i for i, c in enumerate(full) if c == _VS]
        for mask in range(1, 1 << len(spots)):
            drop = {spots[b] for b in range(len(spots)) if mask >> b & 1}
            short = "".join(c for i, c in enumerate(full) if i not in drop)
            if len(short) == 1 and ord(short) < 0x2600:
                continue
            canon.setdefault(short, full)
    lengths: dict[str, list[int]] = {}
    for spelling in canon:
        lengths.setdefault(spelling[0], set()).add(len(spelling))
    by_first = {first: sorted(sizes, reverse=True) for first, sizes in lengths.items()}
    return canon, by_first


_CANON, _LENGTHS = _build()


def _scan(text: str):
    """Yield (start, end, standard spelling) for each emoji, longest match first."""
    if text.isascii():
        return
    lengths, canon, skip = _LENGTHS, _CANON, 0
    for i, ch in enumerate(text):
        if i < skip or ch not in lengths:
            continue
        for size in lengths[ch]:
            found = canon.get(text[i : i + size])
            if found is not None:
                yield i, i + size, found
                skip = i + size
                break


def is_flag(emoji: str) -> bool:
    """Country and region flags: the emoji that are made of letters."""
    return 0x1F1E6 <= ord(emoji[0]) <= 0x1F1FF or (len(emoji) > 1 and 0xE0020 <= ord(emoji[1]) <= 0xE007F)


def is_keycap(emoji: str) -> bool:
    """A digit in a box, or the "10" button."""
    return emoji.endswith("\u20e3") or emoji == "\U0001F51F"


def find_emojis(text: str, bucket_flags: bool = False) -> list[str]:
    """The emoji in ``text``, each in its standard spelling.

    ``bucket_flags`` is the anonymous mode. Every country or region flag is
    returned as the same plain flag: flags are pairs of letters, so a row of
    them can spell a word. Digit keycaps are left out: a phone number typed
    in keycaps would otherwise show which digits it is made of.
    """
    found = [emoji for _s, _e, emoji in _scan(text)]
    if bucket_flags:
        found = [FLAG_BUCKET if is_flag(e) else e for e in found if not is_keycap(e)]
    return found


def split_emoji_runs(text: str) -> list[tuple[str, bool]]:
    """Split text into (chunk, is_emoji) runs, in order."""
    runs, pos = [], 0
    for start, end, _emoji in _scan(text):
        if start > pos:
            runs.append((text[pos:start], False))
        runs.append((text[start:end], True))
        pos = end
    if pos < len(text):
        runs.append((text[pos:], False))
    return runs


def strip_emojis(text: str) -> str:
    return "".join(chunk if not is_emoji else " " for chunk, is_emoji in split_emoji_runs(text))


def _invisible(ch: str) -> bool:
    code = ord(ch)
    return 0xE0000 <= code <= 0xE007F or unicodedata.category(ch) in ("Cf", "Cc", "Co", "Cs") and ch not in "\n\t"


def visible_text(text: str) -> str:
    """Drop characters that cannot be seen (tag characters, direction marks),
    so a quote on a card holds only what a reader can see. Emoji stay whole."""
    return "".join(
        chunk if is_emoji else "".join(c for c in chunk if not _invisible(c))
        for chunk, is_emoji in split_emoji_runs(text)
    )


def find_words(text: str) -> list[str]:
    """Lower-cased words worth counting: 3+ letters, no links, no filler."""
    text = strip_emojis(_URL_RE.sub(" ", text)).lower().replace("’", "'")
    return [w for w in _WORD_RE.findall(text) if len(w) >= 3 and w not in STOP_WORDS]


def word_count(text: str) -> int:
    return len(text.split())


STOP_WORDS = frozenset(
    """
    a about above after again against all also am an and any are aren't around as at back be because been
    before being below between both but by can can't cannot could couldn't did didn't do does doesn't doing
    don't dont down during each even ever every few for from further get gets getting go goes going gonna got
    gotta had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself him
    himself his how how's i i'd i'll i'm i've if im in into is isn't it it's its itself ive just know let
    let's like make me more most much must my myself need no nor not now of off oh ok okay on once one only or
    other ought our ours ourselves out over own really right same say see shall she she'd she'll she's
    should shouldn't so some still such take than that that's thats the their theirs them themselves then
    there there's these they they'd they'll they're they've thing things think this those though through to
    too under until up us very want was wasn't way we we'd we'll we're we've well were weren't what what's
    when when's where where's which while who who's whom why why's will with won't would wouldn't yeah yes
    yet you you'd you'll you're you've your yours yourself yourselves youre cant didnt doesnt isnt wasnt
    wont ill thats whats lets been come came time today tomorrow tonight got will
    media omitted message deleted image video audio sticker gif attached file http https www com
    que los las una uno del por para con como pero mas más esta este eso esa muy también hay ser son
    der die das und ist nicht ich du wir sie mit auf für ein eine den dem auch noch aber wie was
    les des est pas pour que qui dans sur avec une mais plus tout fait être avoir vous nous
    hai nahi kya toh bhi aur mein main hoon tha thi kar raha rahi
    """.split()
)
