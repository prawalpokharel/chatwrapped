"""Rebuild docs/demo.gif from the made-up example chat.

    python docs/make_demo_gif.py            (needs ffmpeg on the PATH)

It runs the real command on the example export, then draws a terminal and
the resulting cards frame by frame, so nothing from the real desktop is shown.
"""

from __future__ import annotations

import contextlib
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from chatwrapped.cli import main
from chatwrapped.png import _emoji_tile, _find_file
from chatwrapped.textutil import split_emoji_runs

ROOT = Path(__file__).resolve().parent.parent
EXPORT = ROOT / "examples" / "WhatsApp Chat - Pizza Friday Crew.zip"
W, H = 1000, 580
TERM = (18, 30, 706, 550)
PHONE = (738, 73, 244, 434)  # x, y, width, height
SIZE, LINE = 16, 21
COMMAND = f'chatwrapped "{EXPORT.name}"'


def mono(size: int):
    for name in ("Menlo.ttc", "DejaVuSansMono.ttf", "consola.ttf"):
        path = _find_file(name)
        if path:
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


FONT = mono(SIZE)
ADVANCE = FONT.getlength("M")


def draw_line(img, draw, x, y, text, fill):
    for chunk, is_emoji in split_emoji_runs(text):
        tile = _emoji_tile(chunk, SIZE + 2) if is_emoji else None
        if tile is not None:
            img.paste(tile, (round(x), round(y)), tile)
            x += ADVANCE * 2
        else:
            draw.text((x, y), chunk, font=FONT, fill=fill)
            x += ADVANCE * len(chunk)


def frame(typed: str, output: list[str], card: Image.Image | None, cursor: bool = True) -> Image.Image:
    img = Image.new("RGB", (W, H), "#0c0a14")
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle(TERM, 12, fill="#16131f", outline="#2c2838")
    for i, colour in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        draw.ellipse((TERM[0] + 16 + i * 20, TERM[1] + 13, TERM[0] + 28 + i * 20, TERM[1] + 25), fill=colour)
    x, y = TERM[0] + 18, TERM[1] + 44
    draw.text((x, y), "$", font=FONT, fill="#c6ff3d")
    draw.text((x + ADVANCE * 2, y), typed, font=FONT, fill="#ffffff")
    if cursor and not output:
        cx = x + ADVANCE * (2 + len(typed))
        draw.rectangle((cx, y + 1, cx + ADVANCE - 1, y + SIZE + 2), fill="#c6ff3d")
    for i, line in enumerate(output):
        fill = "#c6ff3d" if line.split()[:1] in (["Story"], ["Cards"]) else "#d9d6e3"
        if len(line) > 70:  # keep long notes inside the window
            line = line[:69] + "\u2026"
        draw_line(img, draw, x, y + (i + 1) * LINE, line, fill)
    px, py, pw, ph = PHONE
    draw.rounded_rectangle((px - 5, py - 5, px + pw + 5, py + ph + 5), 22, fill="#000000", outline="#2c2838")
    if card is not None:
        mask = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw, ph), 18, fill=255)
        img.paste(card, (px, py), mask)
    return img


def build(target: Path):
    work = Path(tempfile.mkdtemp(prefix="chatwrapped-gif-"))
    captured = io.StringIO()
    with contextlib.redirect_stdout(captured):
        main([str(EXPORT), "--no-open", "-o", str(work / "out")])
    output = captured.getvalue().replace(str(work / "out"), "chatwrapped-out").splitlines()
    cards = [
        Image.open(p).convert("RGB").resize(PHONE[2:], Image.LANCZOS)
        for p in sorted((work / "out" / "cards").glob("*.png"))
    ]

    frames: list[tuple[Image.Image, float]] = []
    frames.append((frame("", [], None), 0.5))
    for n in range(2, len(COMMAND) + 2, 2):
        frames.append((frame(COMMAND[:n], [], None), 0.05))
    frames.append((frame(COMMAND, [], None), 0.45))
    for n in (4, 10, len(output)):
        frames.append((frame(COMMAND, output[:n], None, False), 0.09))
    previous = None
    for i, card in enumerate(cards):
        if previous is not None:
            frames.append((frame(COMMAND, output, Image.blend(previous, card, 0.5), False), 0.07))
        frames.append((frame(COMMAND, output, card, False), 1.6 if i in (1, len(cards) - 1) else 0.8))
        previous = card

    listing = []
    for i, (img, seconds) in enumerate(frames):
        img.save(work / f"f{i:03d}.png")
        listing += [f"file 'f{i:03d}.png'", f"duration {seconds}"]
    listing.append(f"file 'f{len(frames) - 1:03d}.png'")
    (work / "frames.txt").write_text("\n".join(listing))
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", "frames.txt", "-vf",
         "split[a][b];[a]palettegen=max_colors=255:stats_mode=full[p];[b][p]paletteuse=dither=sierra2_4a",
         "-fps_mode", "vfr", str(target)],
        cwd=work, check=True,
    )
    total = sum(s for _f, s in frames)
    print(f"{target}  {target.stat().st_size / 1e6:.2f} MB  {total:.1f} s  {len(frames)} frames")
    shutil.rmtree(work)


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "demo.gif")
