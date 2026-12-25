"""Rebuild src/chatwrapped/_emoji_data.py from Unicode's emoji-test.txt.

    python scripts/build_emoji_data.py path/to/emoji-test.txt

The file comes from https://unicode.org/Public/emoji/latest/emoji-test.txt.
Only fully-qualified sequences are kept. Left out on purpose, because they
can be used to spell words: the "alphanum" subgroup (letter buttons such as
the blood-type signs and the Japanese word buttons), the # and * keycaps,
the copyright, registered and trade mark signs, and the bare components (skin tones, hair pieces).
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

TARGET = Path(__file__).resolve().parent.parent / "src" / "chatwrapped" / "_emoji_data.py"
SKIP_GROUPS = {"Component"}
SKIP_SUBGROUPS = {"alphanum"}
SKIP_SEQUENCES = {"0023 FE0F 20E3", "002A FE0F 20E3", "00A9 FE0F", "00AE FE0F", "2122 FE0F"}


def main(source: str) -> None:
    group = subgroup = version = ""
    kept: list[str] = []
    for line in Path(source).read_text(encoding="utf-8").splitlines():
        if line.startswith("# Version:"):
            version = line.split(":", 1)[1].strip()
        elif line.startswith("# group:"):
            group = line.split(":", 1)[1].strip()
        elif line.startswith("# subgroup:"):
            subgroup = line.split(":", 1)[1].strip()
        elif line and not line.startswith("#"):
            codes, _, rest = line.partition(";")
            codes = codes.strip()
            if not rest.strip().startswith("fully-qualified"):
                continue
            if group in SKIP_GROUPS or subgroup in SKIP_SUBGROUPS or codes in SKIP_SEQUENCES:
                continue
            kept.append("-".join(c.lstrip("0") for c in codes.split()))
    body = "\n".join(textwrap.wrap(" ".join(kept), 110, break_on_hyphens=False))
    TARGET.write_text(
        '"""The emoji this tool recognises: Unicode\'s recommended set (RGI), minus letter-like ones.\n\n'
        f"Built by scripts/build_emoji_data.py from emoji-test.txt, Emoji {version}.\n"
        "Data © Unicode, Inc., used under the Unicode License v3 (LICENSES/Unicode-3.0.txt).\n"
        'Each entry is one emoji as hexadecimal code points joined by "-".\n"""\n\n'
        f'VERSION = "{version}"\n\nSEQUENCES = """\n{body}\n"""\n',
        encoding="utf-8",
    )
    print(f"{len(kept)} emoji, Emoji {version} -> {TARGET}")


if __name__ == "__main__":
    main(sys.argv[1])
