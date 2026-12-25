"""Find the picture for a whole emoji sequence inside the system emoji font.

Pillow can only join a sequence such as "thumbs up + skin tone", a family or
a flag into one glyph when it was built with the optional Raqm library, and
the usual ``pip install Pillow`` is not. Without it each part is drawn on its
own: a yellow thumb, one man, a white flag.

This module looks the sequence up in the font directly and returns the
bitmap the font stores for it. It knows the two bitmap emoji fonts in common
use: Apple Color Emoji (``sbix`` table, glyphs named after their code points)
and Noto Color Emoji (``CBDT`` table, sequences joined by ``GSUB`` ligatures).
Any failure returns None and the caller falls back to Pillow's own drawing.
"""

from __future__ import annotations

import io
import struct
from functools import lru_cache

from PIL import Image

ZWJ, VS16, KEYCAP = 0x200D, 0xFE0F, 0x20E3


def _is_skin(cp: int) -> bool:
    return 0x1F3FB <= cp <= 0x1F3FF


class SequenceFont:
    def __init__(self, path: str):
        from fontTools.ttLib import TTFont

        self.font = TTFont(path, fontNumber=0, lazy=True)
        self.names = set(self.font.getGlyphOrder())
        self.kind = "sbix" if "sbix" in self.font else "cbdt" if "CBDT" in self.font else None
        if self.kind is None:
            raise ValueError("no bitmap emoji table")
        self._ligatures = None
        self._strike = None

    # --- which glyph -----------------------------------------------------
    def glyph(self, emoji: str) -> str | None:
        cps = [ord(c) for c in emoji]
        return self._apple_name(cps) if self.kind == "sbix" else self._ligature_glyph(cps)

    def _apple_name(self, cps: list[int]) -> str | None:
        skins = [cp - 0x1F3FA for cp in cps if _is_skin(cp)]
        parts = [cp for cp in cps if cp not in (ZWJ, VS16) and not _is_skin(cp)]
        people = {0x1F466, 0x1F467, 0x1F468, 0x1F469, 0x1F9D1, 0x1F9D2}
        if len(parts) >= 3 and set(parts) <= people:  # any family: the font keeps one family picture
            return "u1F46A" if "u1F46A" in self.names else None
        gender = ""
        if len(parts) == 2 and parts[1] in (0x2640, 0x2642):  # "woman raising hand" style
            gender = ".W" if parts[1] == 0x2640 else ".M"
        base = "_".join(f"u{cp:04X}" for cp in (parts[:1] if gender else parts))
        tone = "".join(str(n) for n in skins[:2])
        candidates = []
        if gender:
            candidates += [f"{base}.{tone or 0}{gender}", f"{base}.0{gender}"]
        if tone:
            candidates += [f"{base}.{tone}", f"{base}.{tone[0]}"]
        candidates += [base, f"{base}.0"]
        return next((n for n in candidates if n in self.names), None)

    def _ligature_table(self) -> dict:
        if self._ligatures is None:
            table: dict[str, list] = {}
            if "GSUB" in self.font:
                for lookup in self.font["GSUB"].table.LookupList.Lookup:
                    for sub in lookup.SubTable:
                        sub = getattr(sub, "ExtSubTable", sub)
                        for first, ligs in getattr(sub, "ligatures", {}).items():
                            table.setdefault(first, []).extend((tuple(l.Component), l.LigGlyph) for l in ligs)
            for ligs in table.values():
                ligs.sort(key=lambda item: -len(item[0]))
            self._ligatures = table
        return self._ligatures

    def _ligature_glyph(self, cps: list[int]) -> str | None:
        cmap = self.font.getBestCmap()
        table = self._ligature_table()
        for attempt in (cps, [cp for cp in cps if cp != VS16]):
            if any(cp not in cmap for cp in attempt):
                continue
            glyphs = [cmap[cp] for cp in attempt]
            for _ in range(8):
                if len(glyphs) == 1:
                    return glyphs[0]
                for rest, lig in table.get(glyphs[0], ()):
                    if tuple(glyphs[1 : 1 + len(rest)]) == rest:
                        glyphs = [lig] + glyphs[1 + len(rest) :]
                        break
                else:
                    break
        return None

    # --- its picture -----------------------------------------------------
    def image(self, glyph: str) -> Image.Image | None:
        data = self._sbix_png(glyph) if self.kind == "sbix" else self._cbdt_png(glyph)
        if not data:
            return None
        return Image.open(io.BytesIO(data)).convert("RGBA")

    def _sbix_png(self, glyph: str, depth: int = 0) -> bytes | None:
        entry = self.font.reader.tables["sbix"]
        fh = self.font.reader.file
        if self._strike is None:  # use the largest strike
            fh.seek(entry.offset)
            _version, _flags, count = struct.unpack(">HHI", fh.read(8))
            self._strike = entry.offset + struct.unpack(f">{count}I", fh.read(4 * count))[-1]
        gid = self.font.getGlyphID(glyph)
        fh.seek(self._strike + 4 + 4 * gid)
        start, end = struct.unpack(">II", fh.read(8))
        if end - start <= 8:
            return None
        fh.seek(self._strike + start)
        record = fh.read(end - start)
        kind, payload = record[4:8], record[8:]
        if kind == b"png ":
            return payload
        if kind == b"dupe" and depth < 3:
            return self._sbix_png(self.font.getGlyphName(struct.unpack(">H", payload[:2])[0]), depth + 1)
        return None

    def _cbdt_png(self, glyph: str) -> bytes | None:
        self.font["CBLC"]
        for strike in self.font["CBDT"].strikeData:
            bitmap = strike.get(glyph)
            if bitmap is not None:
                return getattr(bitmap, "imageData", None)
        return None


@lru_cache(maxsize=4)
def _open(path: str):
    try:
        return SequenceFont(path)
    except Exception:
        return None


def sequence_image(path: str, emoji: str) -> Image.Image | None:
    """The font's own picture for ``emoji``, or None if it can't be found."""
    font = _open(path)
    if font is None:
        return None
    try:
        glyph = font.glyph(emoji)
        return font.image(glyph) if glyph else None
    except Exception:
        return None
