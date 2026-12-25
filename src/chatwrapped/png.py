"""Draw each card as a 1080x1920 PNG with Pillow, using fonts already on the computer."""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps, features

from .cards import THEMES, Card
from .emojifont import sequence_image
from .textutil import split_emoji_runs

W, H = 1080, 1920
MARGIN = 92
INNER = W - 2 * MARGIN

_FONT_DIRS = [
    "/System/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
    "/Library/Fonts",
    str(Path.home() / "Library/Fonts"),
    "/usr/share/fonts",
    "/usr/local/share/fonts",
    str(Path.home() / ".fonts"),
    str(Path.home() / ".local/share/fonts"),
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
]
# (file name, face style inside a .ttc collection or None)
_FACES = {
    "heavy": [
        ("Avenir Next.ttc", "Heavy"), ("Arial Black.ttf", None), ("seguibl.ttf", None),
        ("HelveticaNeue.ttc", "Bold"), ("Arial Bold.ttf", None), ("arialbd.ttf", None),
        ("DejaVuSans-Bold.ttf", None), ("LiberationSans-Bold.ttf", None), ("NotoSans-Bold.ttf", None),
    ],
    "bold": [
        ("Avenir Next.ttc", "Bold"), ("HelveticaNeue.ttc", "Bold"), ("Arial Bold.ttf", None),
        ("segoeuib.ttf", None), ("arialbd.ttf", None), ("DejaVuSans-Bold.ttf", None),
        ("LiberationSans-Bold.ttf", None), ("NotoSans-Bold.ttf", None),
    ],
    "regular": [
        ("Avenir Next.ttc", "Medium"), ("HelveticaNeue.ttc", "Regular"), ("Arial.ttf", None),
        ("segoeui.ttf", None), ("arial.ttf", None), ("DejaVuSans.ttf", None),
        ("LiberationSans-Regular.ttf", None), ("NotoSans-Regular.ttf", None),
    ],
    # wide language coverage, used when a name or word isn't in Latin letters
    "wide": [
        ("Arial Unicode.ttf", None), ("NotoSans-Regular.ttf", None), ("Nirmala.ttf", None),
        ("msyh.ttc", None), ("DejaVuSans.ttf", None),
    ],
}
_EMOJI_FONTS = [("Apple Color Emoji.ttc", 160), ("NotoColorEmoji.ttf", 109), ("seguiemj.ttf", 109)]
_RAQM = features.check("raqm")


@lru_cache(maxsize=None)
def _find_file(name: str) -> str | None:
    for d in _FONT_DIRS:
        direct = os.path.join(d, name)
        if os.path.isfile(direct):
            return direct
    for d in _FONT_DIRS[4:8]:  # Linux font folders are nested
        if os.path.isdir(d):
            for root, _dirs, files in os.walk(d):
                if name in files:
                    return os.path.join(root, name)
    return None


@lru_cache(maxsize=None)
def _face(weight: str) -> tuple[str, int] | None:
    for name, style in _FACES[weight]:
        path = _find_file(name)
        if not path:
            continue
        if style is None:
            return path, 0
        for index in range(24):
            try:
                if ImageFont.truetype(path, 20, index=index).getname()[1] == style:
                    return path, index
            except OSError:
                break
    return None


@lru_cache(maxsize=None)
def font(weight: str, size: int):
    face = _face(weight)
    if face:
        try:
            return ImageFont.truetype(face[0], size, index=face[1])
        except OSError:
            pass
    if weight == "wide":
        return font("bold", size)
    return ImageFont.load_default(size)


@lru_cache(maxsize=None)
def _emoji_font():
    for name, size in _EMOJI_FONTS:
        path = _find_file(name)
        if path:
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return None


@lru_cache(maxsize=512)
def _emoji_tile(emoji: str, px: int):
    """A colour emoji scaled to ``px`` tall, or None when no emoji font exists."""
    ef = _emoji_font()
    if ef is None:
        return None
    tile = None
    if not _RAQM and len(emoji.replace("\ufe0f", "")) > 1:
        # Skin tones, families and flags are several characters that the font
        # draws as one picture. Without text shaping Pillow can't join them,
        # so fetch the joined picture from the font directly.
        tile = sequence_image(ef.path, emoji)
        if tile is None:  # unknown sequence: show its first part, not a row of parts
            emoji = emoji.split("\u200d")[0]
            emoji = "".join(c for c in emoji if not 0x1F3FB <= ord(c) <= 0x1F3FF) or emoji
            if len(emoji.replace("\ufe0f", "")) > 1:
                tile = sequence_image(ef.path, emoji)
    if tile is None:
        size = ef.size
        tile = Image.new("RGBA", (size * 4, size * 2), (0, 0, 0, 0))
        try:
            ImageDraw.Draw(tile).text((size // 4, size // 4), emoji, font=ef, embedded_color=True)
        except (OSError, ValueError):
            return None
    box = tile.getbbox()
    if not box:
        return None
    tile = tile.crop(box)
    scale = px / max(tile.height, 1)
    return tile.resize((max(1, round(tile.width * scale)), px), Image.LANCZOS)


def _needs_wide(text: str) -> bool:
    return any(ord(c) > 0x24F and not 0x2000 <= ord(c) <= 0x206F for c in text)


class Pen:
    """Text drawing that understands emoji and non-Latin fallback."""

    def __init__(self, img: Image.Image):
        self.img = img
        self.draw = ImageDraw.Draw(img, "RGBA")

    def _pieces(self, text: str, weight: str, size: int):
        first = True
        for chunk, is_emoji in split_emoji_runs(text):
            if is_emoji:
                tile = _emoji_tile(chunk, round(size * 1.12))
                if tile is not None:
                    yield tile, None, tile.width + size * 0.06
                    first = False
                # with no emoji font the emoji is left out, which beats an empty box
                continue
            if first:
                chunk = chunk.lstrip()
            first = False
            if _face(weight) is None:  # the built-in fallback font has no en dash
                chunk = chunk.replace("\u2013", "-")
            f = font("wide" if _needs_wide(chunk) else weight, size)
            yield chunk, f, f.getlength(chunk)

    def width(self, text: str, weight: str, size: int) -> float:
        return sum(w for _c, _f, w in self._pieces(text, weight, size))

    def text(self, x: float, baseline: float, text: str, weight: str, size: int, fill) -> float:
        for piece, f, w in self._pieces(text, weight, size):
            if f is None:
                top = round(baseline - piece.height * 0.84)
                self.img.paste(piece, (round(x), top), piece)
            else:
                self.draw.text((x, baseline), piece, font=f, fill=fill, anchor="ls")
            x += w
        return x

    def wrap(self, text: str, weight: str, size: int, max_width: float, max_lines: int = 0) -> list[str]:
        lines: list[str] = []
        for para in text.split("\n"):
            current = ""
            for word in para.split():
                trial = f"{current} {word}".strip()
                if self.width(trial, weight, size) <= max_width or not current:
                    current = trial
                else:
                    lines.append(current)
                    current = word
            lines.append(current)
        if max_lines and len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = self.ellipsize(lines[-1] + "\u2026", weight, size, max_width)
        return lines

    def ellipsize(self, text: str, weight: str, size: int, max_width: float) -> str:
        if self.width(text, weight, size) <= max_width:
            return text
        while len(text) > 1 and self.width(text.rstrip("\u2026 ") + "\u2026", weight, size) > max_width:
            text = text.rstrip("\u2026 ")[:-1]
        return text.rstrip("\u2026 ") + "\u2026"

    def spaced(self, x: float, baseline: float, text: str, weight: str, size: int, fill, gap: float):
        f = font(weight, size)
        for ch in text:
            self.draw.text((x, baseline), ch, font=f, fill=fill, anchor="ls")
            x += f.getlength(ch) + gap


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    h = hex_colour.lstrip("#")
    return tuple(int(h[i : i + 2], 16) for i in (0, 2, 4))


@lru_cache(maxsize=None)
def _gradient_mask() -> Image.Image:
    big = Image.linear_gradient("L").resize((2400, 2400), Image.BICUBIC).rotate(20, Image.BICUBIC)
    left, top = (2400 - W) // 2, (2400 - H) // 2
    return ImageOps.autocontrast(big.crop((left, top, left + W, top + H)))


def _background(c1, c2, accent) -> Image.Image:
    img = Image.composite(Image.new("RGB", (W, H), c2), Image.new("RGB", (W, H), c1), _gradient_mask())
    # two soft accent circles, drawn at double size so their edges are smooth
    mask = Image.new("L", (W * 2, H * 2), 0)
    d = ImageDraw.Draw(mask)
    d.ellipse((1340, -600, 1340 + 2050, -600 + 2050), fill=34)
    spots = Image.new("L", (W * 2, H * 2), 0)
    ImageDraw.Draw(spots).ellipse((-650, 2850, -650 + 1500, 2850 + 1500), fill=23)
    mask = ImageChops.lighter(mask, spots).resize((W, H), Image.LANCZOS)
    img.paste(Image.new("RGB", (W, H), accent), (0, 0), mask)
    return img


def render_card(card: Card, index: int = 0, total: int = 1) -> Image.Image:
    c1, c2, accent = (_rgb(c) for c in THEMES[card.theme % len(THEMES)])
    img = _background(c1, c2, accent)
    pen = Pen(img)
    white = (255, 255, 255, 255)
    soft = (255, 255, 255, 232)
    ops: list[tuple[float, object]] = []  # (height, draw function taking y)

    def block(height, fn):
        ops.append((height, fn))

    block(40, lambda y: pen.spaced(MARGIN, y + 38, card.kicker.upper(), "bold", 38, accent + (255,), 13))
    block(34, None)

    title_size = 82
    title_lines = pen.wrap(card.title, "heavy", title_size, INNER, 4)
    for line in title_lines:
        block(title_size * 1.1, lambda y, line=line: pen.text(MARGIN, y + title_size * 0.84, line, "heavy", title_size, white))

    if card.big:
        size = 236
        while size > 84 and pen.width(card.big, "heavy", size) > INNER:
            size -= 6
        big = pen.ellipsize(card.big, "heavy", size, INNER)
        block(40, None)
        block(size * 1.04, lambda y: pen.text(MARGIN, y + size * 0.84, big, "heavy", size, accent + (255,)))
        block(30, None)

    sub_at_end = card.id == "awards"
    sub_size = 38 if sub_at_end else 47

    def add_sub():
        for line in pen.wrap(card.sub, "regular", sub_size, INNER, 6):
            block(sub_size * 1.36, lambda y, line=line: pen.text(
                MARGIN, y + sub_size * 0.9, line, "regular", sub_size, (255, 255, 255, 190) if sub_at_end else soft))

    if card.sub and not sub_at_end:
        block(14, None)
        add_sub()

    if card.quote:
        q_size = 39
        lines = pen.wrap(f"\u201c{card.quote}\u201d", "regular", q_size, INNER - 44, 6)
        height = len(lines) * q_size * 1.4

        def draw_quote(y):
            pen.draw.rounded_rectangle((MARGIN, y + 6, MARGIN + 9, y + height - 4), 4, fill=accent + (255,))
            for i, line in enumerate(lines):
                pen.text(MARGIN + 44, y + q_size * 0.95 + i * q_size * 1.4, line, "regular", q_size, (255, 255, 255, 215))

        block(36, None)
        block(height, draw_quote)

    if card.rows:
        block(52, None)
        label_size = 44
        for row in card.rows:
            plain = row.frac is None

            def draw_row(y, row=row, plain=plain):
                # a very long name must not push the other side off the card
                long_value = pen.width(row.value, "bold", label_size) > INNER * 0.55
                value = pen.ellipsize(row.value, "bold", label_size, INNER * 0.55) if long_value else row.value
                value_w = pen.width(value, "bold", label_size)
                label = pen.ellipsize(row.label, "bold", label_size, INNER - value_w - 36)
                pen.text(MARGIN, y + label_size, label, "bold", label_size, white)
                pen.text(W - MARGIN - value_w, y + label_size, value, "bold", label_size,
                         accent + (255,) if plain else (255, 255, 255, 215))
                if plain:
                    pen.draw.line((MARGIN, y + 84, W - MARGIN, y + 84), fill=(255, 255, 255, 42), width=2)
                else:
                    pen.draw.rounded_rectangle((MARGIN, y + 66, W - MARGIN, y + 90), 12, fill=(255, 255, 255, 36))
                    end = MARGIN + max(24, INNER * max(0.0, min(1.0, row.frac)))
                    pen.draw.rounded_rectangle((MARGIN, y + 66, end, y + 90), 12, fill=accent + (255,))

            block(110 if plain else 122, draw_row)

    if card.sub and sub_at_end:
        block(40, None)
        add_sub()

    total_h = sum(h for h, _fn in ops)
    y = max(150.0, (H - total_h) / 2 - 10)
    for height, fn in ops:
        if fn:
            fn(y)
        y += height

    # story-style progress ticks and the wordmark
    gap, left = 10, 44
    seg = (W - 2 * left - gap * (total - 1)) / max(total, 1)
    for i in range(total):
        x = left + i * (seg + gap)
        pen.draw.rounded_rectangle((x, 40, x + seg, 49), 5, fill=(255, 255, 255, 255 if i <= index else 70))
    pen.spaced(MARGIN, H - 86, "CHATWRAPPED", "bold", 31, (255, 255, 255, 140), 5)
    return img


def save_cards(cards: list[Card], folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    if not emoji_supported():  # an emoji card without emoji is just empty bars
        cards = [c for c in cards if c.id != "emoji"]
    paths = []
    for i, card in enumerate(cards):
        path = folder / f"{i + 1:02d}-{card.id}.png"
        render_card(card, i, len(cards)).save(path, optimize=True)
        paths.append(path)
    return paths


def shaping_note(cards: list[Card]) -> str | None:
    """A note for scripts whose letters must be joined, when Pillow can't join them."""
    if _RAQM:
        return None
    text = " ".join(f"{c.title} {c.big} {c.sub} {c.quote} " + " ".join(r.label + r.value for r in c.rows) for c in cards)
    if any(0x0590 <= ord(ch) <= 0x08FF or 0x0900 <= ord(ch) <= 0x0DFF for ch in text):
        return (
            "Some names or words here use a script whose letters join together (such as Devanagari "
            "or Arabic). The PNG cards may draw those letters unjoined. The HTML story shows them correctly."
        )
    return None


def emoji_supported() -> bool:
    return _emoji_font() is not None


if __name__ == "__main__":  # pragma: no cover
    print("fonts:", {k: _face(k) for k in _FACES}, "emoji:", emoji_supported(), "raqm:", _RAQM, file=sys.stderr)
