"""Command line entry point: ``chatwrapped WhatsApp-Chat.zip``."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import webbrowser
from datetime import datetime
from pathlib import Path

from . import __version__
from .model import ChatWrappedError

_SOURCES = {"whatsapp": "WhatsApp", "instagram": "Instagram", "imessage": "iMessage"}

_EPILOG = """examples:
  chatwrapped "WhatsApp Chat - Pizza Friday Crew.zip"
  chatwrapped instagram-export.zip --chat "pizza"
  chatwrapped chat.zip --anonymize --year 2026
  chatwrapped --demo            try it on a made-up chat first

Everything runs on this computer. Nothing is uploaded, ever.
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="chatwrapped",
        description="Turn a chat export into a Wrapped-style story and shareable cards, on your own machine.",
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("export", nargs="?", help="the exported chat: a WhatsApp .zip/.txt, an Instagram .zip/.json/folder, or the word 'imessage'")
    p.add_argument("-o", "--out", default="chatwrapped-out", help="folder to save the story and cards in (default: chatwrapped-out)")
    p.add_argument("--anonymize", action="store_true", help="for posting: names become Person A, Person B... and nothing taken from what people wrote is shown (no top words, no quote)")
    p.add_argument("--quote", action="store_true", help="show the start of the longest message on its card (off by default)")
    p.add_argument("--show-numbers", action="store_true", help="show phone numbers and email addresses in full instead of masking them")
    p.add_argument("--timezone", metavar="ZONE", help="Instagram and iMessage: the timezone for message times, like Asia/Kathmandu (default: this computer's)")
    p.add_argument("--year", type=int, help="only count messages from this year")
    p.add_argument("--chat", help="for Instagram and iMessage: part of the conversation's name to pick")
    p.add_argument("--rename", action="append", default=[], metavar="OLD=NEW", help="show a different name for someone (can be repeated)")
    p.add_argument("--format", choices=sorted(_SOURCES), help="skip auto-detection and force a format")
    p.add_argument("--date-order", choices=["dmy", "mdy", "ymd"], help="WhatsApp only: force day-first, month-first or year-first dates")
    p.add_argument("--gap-hours", type=float, default=6.0, help="hours of silence that end a conversation (default: 6)")
    p.add_argument("--no-open", action="store_true", help="don't open the story in the browser")
    p.add_argument("--no-png", action="store_true", help="skip the PNG cards")
    p.add_argument("--json", action="store_true", help="also save the raw numbers as stats.json")
    p.add_argument("--demo", action="store_true", help="run on a built-in made-up group chat")
    p.add_argument("--debug", action="store_true", help="show technical details when something goes wrong")
    p.add_argument("--version", action="version", version=f"chatwrapped {__version__}")
    return p


def _timezone(name: str | None):
    """Return (tzinfo or None for local, label to show, short wording for a card)."""
    if not name or name.lower() == "local":
        local = datetime.now().astimezone().tzname() or "local time"
        return None, f"{local}, this computer's timezone", f"in {local} time"
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name), name, f"in {name} time"
    except Exception:
        raise ChatWrappedError(
            f"I don't know a timezone called '{name}'. Use a name like Asia/Kathmandu, "
            "Europe/London or America/New_York."
        ) from None


def _refuse_leftovers(out: Path, writing_json: bool) -> None:
    """Stop an --anonymize run from saving next to files that may still show real names.

    Files this tool is known to have written are already gone by now. What is
    left came from somewhere else, or from a run whose record was deleted.
    """
    from .outputs import looks_like_card

    left = []
    if (out / "stats.json").exists() and not writing_json:
        left.append("stats.json")
    cards = out / "cards"
    if cards.is_dir():
        left += sorted(f"cards/{p.name}" for p in cards.iterdir() if looks_like_card(p.name))
    if left:
        shown = ", ".join(left[:3]) + (f" and {len(left) - 3} more" if len(left) > 3 else "")
        raise ChatWrappedError(
            f"'{out}' already holds files I can't account for ({shown}). They may show real names, "
            "and I won't put anonymous cards next to them.\n"
            "Delete them, or save somewhere empty with --out, for example --out wrapped-anon"
        )


def run(args: argparse.Namespace) -> int:
    from . import progress
    from .anonymize import anonymize, mask_contacts, mask_inside, masked, rename
    from .cards import build_cards
    from .html import render_html
    from .outputs import clear_previous, in_the_way, write_manifest
    from .parsers import load_chat
    from .stats import compute

    progress.begin()
    if args.gap_hours <= 0:
        raise ChatWrappedError("--gap-hours has to be more than 0.")
    tz, tz_label, clock = _timezone(args.timezone)
    options = {"fmt": args.format, "chat": args.chat, "date_order": args.date_order, "tz": tz}

    if args.demo:
        from .demo import TITLE, write_demo_zip

        with tempfile.TemporaryDirectory(prefix="chatwrapped-") as folder:  # removed again afterwards
            chat = load_chat(str(write_demo_zip(Path(folder) / f"WhatsApp Chat - {TITLE}.zip")), **options)
    elif args.export:
        chat = load_chat(args.export, **options)
    else:
        raise ChatWrappedError(
            "Tell me which chat export to read, like this:\n"
            '  chatwrapped "WhatsApp Chat - Friends.zip"\n'
            "No export yet? Try the built-in example:  chatwrapped --demo"
        )

    if chat.source == "whatsapp":
        times = "as written in the export (the clock of the phone that exported it)"
        clock = "by the exporting phone's clock"
        if args.timezone:
            chat.notes.append("--timezone has no effect on WhatsApp exports: they only hold the time as the phone showed it.")
    else:
        times = f"{tz_label}. Change with --timezone"

    pairs = {}
    for item in args.rename:
        old, sep, new = item.partition("=")
        if not sep or not old.strip() or not new.strip():
            raise ChatWrappedError(f"--rename needs the form OLD=NEW, for example --rename \"+15551234=Sam\". I got '{item}'.")
        pairs[old.strip()] = new.strip()
    if pairs:
        unknown = [o for o in pairs if o not in chat.participants]
        if unknown and args.anonymize:  # an error must not print the names --anonymize is there to hide
            raise ChatWrappedError(
                "--rename: one of the names you gave isn't in this chat. I'm not listing the names "
                "because --anonymize is on.\n--rename changes nothing under --anonymize anyway, "
                "so you can leave it out."
            )
        if unknown:
            show = (lambda n: n) if args.show_numbers else (lambda n: masked(n) or mask_inside(n))
            raise ChatWrappedError(
                f"--rename: nobody in this chat is called '{show(unknown[0])}'. "
                f"The names are: {', '.join(show(n) for n in chat.participants)}."
                + ("" if args.show_numbers else "\nPhone numbers are shortened here. Add --show-numbers to see them in full.")
            )
        chat = rename(chat, pairs)

    if args.anonymize:
        chat = anonymize(chat)
    elif not args.show_numbers:
        chat = mask_contacts(chat)

    progress.tick("counting")
    stats = compute(chat, gap_hours=args.gap_hours, year=args.year, anonymous=args.anonymize,
                    keep_text=args.quote and not args.anonymize)
    quoted = stats["longest_message"]
    if quoted and quoted.get("text") and not args.show_numbers:
        quoted["text"] = mask_inside(quoted["text"], keep_invisible=True)  # a number inside the quote
    stats["times"] = times
    stats["clock"] = clock
    cards = build_cards(stats)

    out = Path(args.out).expanduser()
    if out.exists() and not out.is_dir():
        raise ChatWrappedError(
            f"'{out}' is a file, and I need a folder to save the story and cards in. "
            "Pick a folder name with --out, for example --out wrapped"
        )
    try:
        out.mkdir(parents=True, exist_ok=True)
        clear_previous(out)  # never leave an earlier run's files next to this one's
        if args.anonymize:
            _refuse_leftovers(out, args.json)
        blocked = in_the_way(out, story=True, stats=args.json, cards=not args.no_png)
        if blocked:
            shown = ", ".join(blocked[:3]) + (f" and {len(blocked) - 3} more" if len(blocked) > 3 else "")
            raise ChatWrappedError(
                f"'{out}' already has {shown}, and I didn't write {'it' if len(blocked) == 1 else 'them'} "
                "(or it was changed since), so I won't overwrite.\n"
                "Move the file away, or save somewhere else with --out, for example --out wrapped-2"
            )
        story = out / "story.html"
        story.write_text(render_html(cards, stats["title"]), encoding="utf-8")
        written = [story]
        if args.json:
            (out / "stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
            written.append(out / "stats.json")
        pngs = []
        if not args.no_png:
            from .png import emoji_supported, save_cards, shaping_note

            progress.tick("drawing the cards")
            pngs = save_cards(cards, out / "cards")
            written += pngs
            if not emoji_supported():
                chat.notes.append("No colour emoji font was found on this computer, so the PNG cards leave emoji out. The HTML story shows them all.")
            if shaping_note(cards):
                chat.notes.append(shaping_note(cards))
        write_manifest(out, written)
    except PermissionError:
        raise ChatWrappedError(
            f"I'm not allowed to save files in '{out}'. Pick another folder with --out, for example --out ~/Desktop/wrapped"
        ) from None
    except OSError as exc:
        raise ChatWrappedError(
            f"I couldn't save the files in '{out}' ({exc.strerror or 'the disk refused'}). "
            "Pick another folder with --out, for example --out ~/Desktop/wrapped"
        ) from None

    say = print
    say()
    say(f"  {stats['title']}  ·  {_SOURCES.get(stats['source'], stats['source'])}  ·  "
        f"{stats['total_messages']:,} {'message' if stats['total_messages'] == 1 else 'messages'}  ·  {len(stats['people'])} {'person' if len(stats['people']) == 1 else 'people'}")
    say()
    for card in cards:
        if card.big and card.id != "intro":
            say(f"  {card.kicker:<15} {card.big}")
    say()
    say(f"  Story   {story}")
    if pngs:
        say(f"  Cards   {out / 'cards'}  ({len(pngs)} PNGs, 1080x1920)")
    say(f"  Times   {times}")
    for note in chat.notes:
        say(f"  Note    {note}")
    if args.anonymize:
        say("  Privacy Names are replaced and nothing people wrote is shown, only emoji and numbers.")
    else:
        showing = "names and a message quote" if args.quote else "names"
        say(f"  Privacy The cards show {showing}. Look them over before posting, or add --anonymize.")
    say("  Everything stayed on this computer. Nothing was uploaded.")
    say()

    if not args.no_open:
        try:
            webbrowser.open(story.resolve().as_uri())
        except Exception:  # a missing browser should never fail the run
            pass
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # emoji in names must not crash old Windows consoles
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except ChatWrappedError as exc:
        print(f"\nchatwrapped: {exc}\n", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except Exception as exc:
        if args.debug:
            raise
        print(
            "\nchatwrapped: something unexpected went wrong while reading this chat.\n"
            f"  ({type(exc).__name__}: {exc})\n"
            "Run the same command with --debug to see the details, and please report it.\n",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
