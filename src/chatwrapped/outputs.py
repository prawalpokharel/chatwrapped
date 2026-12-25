"""Keep track of the files a run writes, so the next run can clean them up.

Without this, a ``stats.json`` with real names from an earlier run would sit
next to a later ``--anonymize`` story. Only files this tool wrote are ever
removed: the ones listed in its own manifest, or, for folders written before
the manifest existed, files that are recognisably its own.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

MANIFEST = ".chatwrapped-files.json"
_CARD_FILE = re.compile(r"^\d\d-[a-z]+\.png$")


def _inside(out: Path, relative: str) -> Path | None:
    try:
        target = out / relative
        target.resolve().relative_to(out.resolve())
    except (ValueError, OSError):
        return None
    return target if target.is_file() and not target.is_symlink() else None


def checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _recognised(out: Path, relative: str) -> bool:
    """True when a file with no recorded checksum is still plainly this tool's own."""
    target = out / relative
    try:
        if relative == "story.html":
            return "Chat Wrapped</title>" in target.read_text(encoding="utf-8", errors="replace")[:3000]
        if relative == "stats.json":
            data = json.loads(target.read_text(encoding="utf-8"))
            return isinstance(data, dict) and "total_messages" in data and "gap_hours" in data
        if relative.startswith("cards/") and looks_like_card(target.name):
            with open(target, "rb") as handle:
                return handle.read(8) == b"\x89PNG\r\n\x1a\n"
    except (ValueError, OSError):
        pass
    return False


def clear_previous(out: Path) -> list[str]:
    """Remove what an earlier run wrote into ``out``. Returns what was removed.

    A file is removed only if it is still exactly what this tool wrote: its
    checksum has to match the one recorded at the time. A file that was edited
    or swapped for another since then belongs to the user and is left alone.
    """
    removed: list[str] = []
    manifest = out / MANIFEST
    listed: dict[str, str | None] = {}
    if manifest.is_file():
        try:
            files = json.loads(manifest.read_text(encoding="utf-8")).get("files", {})
            if isinstance(files, dict):
                listed = {k: v for k, v in files.items() if isinstance(k, str) and isinstance(v, str)}
            elif isinstance(files, list):  # written before checksums were recorded
                listed = {f: None for f in files if isinstance(f, str)}
        except (ValueError, OSError, AttributeError):
            listed = {}
    else:
        listed = {f: None for f in _legacy_outputs(out)}
    for relative, recorded in listed.items():
        target = _inside(out, relative)
        if target is None:
            continue
        try:
            ours = checksum(target) == recorded if recorded else _recognised(out, relative)
        except OSError:
            ours = False
        if ours:
            target.unlink()
            removed.append(relative)
    if manifest.is_file():
        manifest.unlink()
    cards = out / "cards"
    if cards.is_dir() and not any(cards.iterdir()):
        cards.rmdir()
    return removed


def in_the_way(out: Path, story: bool, stats: bool, cards: bool) -> list[str]:
    """Files already sitting where this run would write. They are not ours
    (those are gone by now), so they must not be overwritten."""
    found = []
    if story and (out / "story.html").exists():
        found.append("story.html")
    if stats and (out / "stats.json").exists():
        found.append("stats.json")
    folder = out / "cards"
    if cards and folder.is_dir():
        found += sorted(f"cards/{p.name}" for p in folder.iterdir() if looks_like_card(p.name))
    return found


def _legacy_outputs(out: Path) -> list[str]:
    """Outputs of a version that kept no manifest, recognised by their content."""
    story = out / "story.html"
    try:
        if not story.is_file() or "Chat Wrapped</title>" not in story.read_text(encoding="utf-8", errors="replace")[:3000]:
            return []
    except OSError:
        return []
    found = ["story.html"]
    stats = out / "stats.json"
    if stats.is_file():
        try:
            data = json.loads(stats.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "total_messages" in data and "gap_hours" in data:
                found.append("stats.json")
        except (ValueError, OSError):
            pass
    cards = out / "cards"
    if cards.is_dir():
        found += [f"cards/{p.name}" for p in cards.iterdir() if _CARD_FILE.match(p.name)]
    return found


_CARD_IDS = {
    "intro", "carry", "starter", "reply", "busiest", "streak", "emoji", "words", "essay", "night",
    "silence", "ghost", "awards", "leftonread",
}


def looks_like_card(name: str) -> bool:
    """True for a file named the way this tool names its card images."""
    return bool(_CARD_FILE.match(name)) and name[3:-4] in _CARD_IDS


def write_manifest(out: Path, files: list[Path]) -> None:
    """Record each written file with its checksum, so only an untouched file is ever removed."""
    listed = {str(f.relative_to(out)).replace("\\", "/"): checksum(f) for f in sorted(files)}
    (out / MANIFEST).write_text(json.dumps({"files": listed}, indent=1), encoding="utf-8")
