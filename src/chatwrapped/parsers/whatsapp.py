"""WhatsApp "Export chat" parser (.txt or .zip).

Handles both line styles WhatsApp produces:

    iOS       [31/12/2025, 21:41:07] Maya: happy new year
    Android   31/12/2025, 21:41 - Maya: happy new year

and the date styles that depend on the phone's region: day-first, month-first
or year-first, with ``/``, ``.`` or ``-`` separators, 2- or 4-digit years, and
12- or 24-hour clocks.
"""

from __future__ import annotations

import re
import zipfile
from datetime import datetime
from pathlib import Path

from ..limits import MAX_LINE_BYTES, check_size, iter_lines
from ..progress import tick
from ..model import MEDIA, SYSTEM, TEXT, Chat, ChatWrappedError, Message

_INVISIBLE = "‎‏‪‫‬﻿"
_PM_WORDS = ("오후", "下午", "午後", "PM", "pm")  # Korean, Chinese, Japanese
_AM_WORDS = ("오전", "上午", "午前", "AM", "am")
_DATE = r"(?P<d1>\d{1,4})\s?[./-]\s?(?P<d2>\d{1,2})\s?[./-]\s?(?P<d3>\d{1,4})\.?"
_TIME = (
    rf"(?:(?P<pre>{'|'.join(_PM_WORDS + _AM_WORDS)})\s?)?"
    r"(?P<h>\d{1,2})[:.](?P<mi>\d{2})(?:[:.](?P<s>\d{2}))?(?:\s?(?P<ap>[AaPp])\.?\s?[Mm]\.?)?"
)
_IOS = re.compile(rf"^\[{_DATE},?\s+{_TIME}\]\s?(?P<rest>.*)$", re.S)
_ANDROID = re.compile(rf"^{_DATE},?\s+{_TIME}\s+[-–]\s(?P<rest>.*)$", re.S)

# "<Media omitted>" on Android is always in angle brackets, in every language.
# iPhones write a bare phrase ("image omitted", "image absente", "Bild weggelassen").
_MEDIA_NOUN = (
    r"image|photo|video|vidéo|vídeo|audio|áudio|sticker|gif|document|contact card|voice message|"
    r"video note|note vidéo|message vocal|autocollant|fiche contact|"
    r"imagen|foto|documento|nota de voz|tarjeta de contacto|imagem|figurinha|cartão do contato|"
    r"bild|dokument|sprachnachricht|kontaktkarte|immagine|documento|adesivo|scheda contatto|"
    r"afbeelding|document|contactkaart|görüntü|belge|çıkartma|gambar|dokumen|stiker"
)
_MEDIA_VERB = (
    r"omitted|absente?s?|omise?s?|manquante?|omitid[oa]|ocultad?[oa]|omess[oa]|esclus[oa]|"
    r"weggelassen|weggelaten|dahil edilmedi|tidak disertakan"
)
_MEDIA = re.compile(
    rf"^(?:<[^<>]{{3,60}}>"
    rf"|(?:{_MEDIA_NOUN}) (?:{_MEDIA_VERB})"
    r"|.{1,120}\((?:file attached|Datei angehängt|archivo adjunto|fichier joint|arquivo anexado|"
    r"file allegato|bestand bijgevoegd)\))$",
    re.I,
)
# A marked iPhone line ending in one of these verbs is media even with a noun we don't list.
_MEDIA_MARKED = re.compile(rf"^[^\W\d_][\w .'’-]{{1,30}} (?:{_MEDIA_VERB})$", re.I)

# Lines that carry a sender but are not something the person wrote.
_NOT_A_MESSAGE = re.compile(
    r"^(?:this message was deleted|you deleted this message|null|"
    r"missed (?:voice|video|group) call|waiting for this message|"
    r"diese nachricht wurde gelöscht|du hast diese nachricht gelöscht|"
    r"se eliminó este mensaje|eliminaste este mensaje|"
    r"ce message a été supprimé|vous avez supprimé ce message|"
    r"(?:esta )?mensagem (?:foi )?apagada|você apagou esta mensagem|"
    r"questo messaggio è stato eliminato|hai eliminato questo messaggio|"
    r"dit bericht is verwijderd|u hebt dit bericht verwijderd|je hebt dit bericht verwijderd|"
    r"bu mesaj silindi|bu mesajı sildiniz|pesan ini telah dihapus|anda telah menghapus pesan ini|"
    r"данное сообщение удалено|"
    r"вы удалили данное сообщение)\.?$",
    re.I,
)
# Polls, shared locations and contact cards count as a message, but their
# wording is WhatsApp's, not the sender's, so it must not reach the word stats.
_WIDGET = re.compile(
    r"^(?:POLL|UMFRAGE|ENCUESTA|SONDAGE|ENQUETE|SONDAGGIO|PEILING|ANKET)\s?:\s*\n"
    r"|^(?:location|live location shared|standort|ubicación|localisation|localização|posizione)\s?:\s?https?://"
    r"|^[^\n]{1,80}\.vcf \(",
    re.I,
)
# Group events ("Ana added Ben", "Cy left"). On Android these lines have no
# sender at all. On iPhone they carry a sender and an invisible marker. A line
# with a sender and no marker is always a real message: "then he left" and
# "I added sugar" are things people say.
_SYSTEM_EVENTS = re.compile(
    r"messages and calls are end-to-end encrypted|created (?:this )?group|"
    r"changed the (?:subject|group description|group name|group)|"
    r"changed this group's|security code (?:with .{1,60} )?changed|joined using|"
    r"disappearing messages|\b(?:added|removed) .{1,80}$|\b(?:left|joined)$|pinned a message|"
    r"changed (?:their|to a new) (?:phone )?number|is a contact|"
    r"ende-zu-ende-verschlüsselt|cifrados? de extremo a extremo|chiffrés? de bout en bout|"
    r"criptografia de ponta a ponta|crittografati end-to-end|"
    # other languages: enough to recognise a "sender" that is really an event
    r"hat (?:den betreff|die gruppe|das gruppenbild|die gruppenbeschreibung)|hat .{1,60} hinzugef\u00fcgt|"
    r"hat die gruppe verlassen|cambi\u00f3 el (?:asunto|nombre)|a\u00f1adi\u00f3 a |sali\u00f3 del grupo|"
    r"a modifi\u00e9 (?:le sujet|l'ic\u00f4ne|la description)|a ajout\u00e9 |a quitt\u00e9 le groupe|"
    r"mudou o (?:nome|assunto)|adicionou |saiu do grupo|ha (?:cambiato|modificato) l'oggetto|ha aggiunto ",
    re.I,
)
_QUOTES = dict.fromkeys(map(ord, "\u201c\u201d\u201e\u00ab\u00bb"), '"')


def _is_event_text(sender: str) -> bool:
    """True when the text before the first colon is an event, not a name.

    'Ana changed the subject to "Trip: Goa"' splits at the colon inside the
    quotes, which leaves a quotation mark that never closes.
    """
    return sender.translate(_QUOTES).count('"') % 2 == 1 or bool(_SYSTEM_EVENTS.search(sender))
_EDITED = tuple(
    mark.lower()
    for mark in (
        "<This message was edited>", "<Diese Nachricht wurde bearbeitet>", "<Se edit\u00f3 este mensaje>",
        "<Ce message a \u00e9t\u00e9 modifi\u00e9>", "<Mensagem editada>", "<Questo messaggio \u00e8 stato modificato>",
    )
)


def _drop_edited(text: str) -> str:
    """Remove WhatsApp's "edited" marker from the end of a message."""
    trimmed = text.rstrip()
    lowered = trimmed[-80:].lower()
    for mark in _EDITED:
        if lowered.endswith(mark):
            return trimmed[: -len(mark)].rstrip()
    return trimmed


def _clean(line: str) -> str:
    return line.replace(" ", " ").replace("\xa0", " ")


def _strip_invisible(text: str) -> str:
    return text.translate({ord(c): None for c in _INVISIBLE})


def _match_header(line: str):
    stripped = line.lstrip(_INVISIBLE)
    return _IOS.match(stripped) or _ANDROID.match(stripped)


def _to_datetime(h, order: str) -> datetime:
    a, b, c = int(h.group("d1")), int(h.group("d2")), int(h.group("d3"))
    if order == "ymd":
        year, month, day = a, b, c
    elif order == "mdy":
        month, day, year = a, b, c
    else:
        day, month, year = a, b, c
    if year < 100:
        year += 2000
    hour = int(h.group("h"))
    pre, ap = h.group("pre"), h.group("ap")
    if pre or ap:
        pm = pre in _PM_WORDS if pre else ap.lower() == "p"
        hour = hour % 12 + (12 if pm else 0)
    return datetime(year, month, day, hour, int(h.group("mi")), int(h.group("s") or 0))


def _pick_date_order(headers: list, forced: str | None) -> tuple[str, str | None]:
    """Decide whether dates are day-first, month-first or year-first.

    Returns the order and, when the chat itself could not settle it, a note
    for the user. Evidence is taken from the whole chat, strongest first.
    """
    if forced:
        return forced, None
    if headers and len(headers[0].group("d1")) == 4:
        return "ymd", None
    firsts = [int(h.group("d1")) for h in headers]
    seconds = [int(h.group("d2")) for h in headers]
    # 1. a value above 12 can only be a day
    if any(v > 12 for v in firsts):
        return "dmy", None
    if any(v > 12 for v in seconds):
        return "mdy", None

    # 2. an export is written in time order, so dates must never go backwards
    def backwards(order: str) -> int:
        count, prev = 0, None
        for h in headers:
            try:
                cur = _to_datetime(h, order)
            except ValueError:
                count += 1
                continue
            if prev and cur < prev:
                count += 1
            prev = cur
        return count

    back_dmy, back_mdy = backwards("dmy"), backwards("mdy")
    if back_dmy != back_mdy:
        return ("mdy" if back_mdy < back_dmy else "dmy"), None

    # 3. over a chat the day changes far more often than the month
    changes_first = sum(a != b for a, b in zip(firsts, firsts[1:]))
    changes_second = sum(a != b for a, b in zip(seconds, seconds[1:]))
    if changes_first != changes_second:
        return ("dmy" if changes_first > changes_second else "mdy"), None

    # 4. nothing in the dates decides it. US phones write 3/4/25, 9:00 AM:
    #    no leading zeros, two-digit year, AM/PM. Everything else is day-first.
    us_style = all(
        h.group("ap") and len(h.group("d3")) == 2 and not h.group("d1").startswith("0")
        and not h.group("d2").startswith("0")
        for h in headers
    )
    order = "mdy" if us_style else "dmy"
    sample = f"{headers[0].group('d1')}/{headers[0].group('d2')}"
    read_as = "month/day" if order == "mdy" else "day/month"
    other = "dmy" if order == "mdy" else "mdy"
    note = (
        f"The dates in this chat can be read two ways. I read {sample} as {read_as}. "
        f"If the dates on the cards look wrong, run again with --date-order {other}."
    )
    return order, note


def _split_sender(body: str, known_long: set[str]) -> tuple[str, str, str]:
    """Split "Name: text". Names that contain ': ' themselves are in ``known_long``."""
    for name in known_long:
        if body.startswith(name + ": "):
            return name, ": ", body[len(name) + 2 :]
    sender, sep, text = body.partition(": ")
    if not sep and body.endswith(":"):
        return body[:-1], ":", ""
    return sender, sep, text


def _names_with_colons(bodies) -> set[str]:
    """Find senders whose name contains ': ', like "Dr. Strange: MD".

    Splitting at the first colon would cut such a name short. If every line
    from "Dr. Strange" goes on with "MD: " and then says different things,
    "MD" belongs to the name.
    """
    # per short name: [lines seen, the second part of the name, still consistent, a few different endings]
    seen: dict[str, list] = {}
    for body in bodies:
        short, sep, rest = body.partition(": ")
        if not sep:
            continue
        state = seen.get(short)
        if state is None:
            second, sep2, _ = rest.partition(": ")
            ok = bool(sep2 and second and len(second) <= 30 and "\n" not in second)
            state = seen[short] = [0, second if ok else "", ok, set()]
        state[0] += 1
        if state[2]:
            prefix = state[1] + ": "
            if not rest.startswith(prefix):
                state[2] = False
                state[3].clear()
            elif len(state[3]) < 2:
                state[3].add(rest[len(prefix) :])
    found = set()
    for short, (count, second, ok, tails) in seen.items():
        if ok and count >= 3 and len(tails) >= 2:
            found.add(f"{short}: {second}")
    return found


class _Header:
    """The date and time parts of one message line, without the line itself."""

    __slots__ = ("d1", "d2", "d3", "h", "mi", "s", "pre", "ap")

    def __init__(self, match):
        for name in self.__slots__:
            setattr(self, name, match.group(name))

    def group(self, name: str):
        return getattr(self, name)


def parse_text(raw, title: str = "Chat", date_order: str | None = None) -> Chat:
    """Parse an export given as one string or as an iterable of lines."""
    lines = raw.splitlines() if isinstance(raw, str) else raw
    blocks: list[list] = []  # [header match, text]
    for line in lines:
        if len(line) > MAX_LINE_BYTES:
            line = line[:MAX_LINE_BYTES]
        line = _clean(line)
        h = _match_header(line[:200]) and _match_header(line)
        if h:
            blocks.append([_Header(h), h.group("rest")])
        elif blocks and len(blocks[-1][1]) < MAX_LINE_BYTES:
            blocks[-1][1] += "\n" + line  # a multi-line message continues

    if not blocks:
        raise ChatWrappedError(
            "This text file doesn't look like a WhatsApp export: I couldn't find any "
            "lines that start with a date and time.\n"
            "Make sure you used 'Export chat' inside WhatsApp and picked 'Without media'."
        )

    order, note = _pick_date_order([b[0] for b in blocks], date_order)
    chat = Chat(title=title, source="whatsapp")
    if note:
        chat.notes.append(note)
    long_names = _names_with_colons(_strip_invisible(b[1]) for b in blocks)
    skipped = 0
    count = len(blocks)
    blocks.reverse()  # so each one can be let go as soon as it has become a message
    names: dict[str, str] = {}
    while blocks:
        h, body = blocks.pop()
        if not len(blocks) % 50_000:
            tick(lambda: f"sorting out the messages, {count - len(blocks):,} of {count:,}")
        try:
            ts = _to_datetime(h, order)
        except ValueError:
            skipped += 1
            continue
        sender, sep, text = _split_sender(body, long_names)
        marked = text.startswith("‎") or sender.startswith("‎")
        sender = _strip_invisible(sender).strip()
        sender = names.setdefault(sender, sender)  # one copy of each name, not one per message
        text = _drop_edited(_strip_invisible(text)).strip()
        if not sep or not sender or len(sender) > 80 or "\n" in sender or _is_event_text(sender):
            chat.messages.append(Message(ts, None, _strip_invisible(body).strip(), SYSTEM))
        elif _MEDIA.match(text) or (marked and _MEDIA_MARKED.match(text)) or _WIDGET.match(text):
            chat.messages.append(Message(ts, sender, "", MEDIA))
        elif _NOT_A_MESSAGE.match(text):
            chat.messages.append(Message(ts, None, text, SYSTEM))
        elif marked and (not text or _SYSTEM_EVENTS.search(text)):
            chat.messages.append(Message(ts, None, text, SYSTEM))
        else:
            chat.messages.append(Message(ts, sender, text, TEXT))
    if skipped:
        chat.notes.append(f"Skipped {skipped} lines with dates I couldn't read.")
    return chat


def _title_from_name(name: str) -> str:
    stem = Path(name).stem
    m = re.match(r"(?i)whatsapp[ _-]chat(?:[ _-]+with)?[ _-]+(.+)", stem)
    if m:
        return m.group(1).strip(" -_") or "Chat"
    if stem.lower() in {"_chat", "chat"}:
        return "Chat"
    return stem


def _decode(data: bytes) -> str:
    return data.decode("utf-8-sig", errors="replace")


def _txt_members(zf: zipfile.ZipFile) -> list[str]:
    return [n for n in zf.namelist() if n.lower().endswith(".txt") and not n.startswith("__MACOSX")]


class WhatsAppParser:
    name = "whatsapp"

    def sniff(self, path: Path) -> bool:
        if path.is_dir():
            return False
        suffix = path.suffix.lower()
        if suffix == ".zip":
            try:
                with zipfile.ZipFile(path) as zf:
                    return bool(_txt_members(zf)) and not any(
                        n.endswith(".json") and "message_" in n for n in zf.namelist()
                    )
            except zipfile.BadZipFile:
                return False
        if suffix == ".txt":
            with open(path, "rb") as f:
                head = _decode(f.read(4000))
            return any(_match_header(_clean(line)) for line in head.splitlines()[:25])
        return False

    def parse(self, path: Path, date_order: str | None = None, **_ignored) -> Chat:
        title = _title_from_name(path.name)
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as zf:
                members = _txt_members(zf)
                if not members:
                    raise ChatWrappedError(
                        "This zip has no chat .txt file inside. Export the chat again "
                        "from WhatsApp and pass me the zip it gives you."
                    )
                member = max(members, key=lambda n: zf.getinfo(n).file_size)
                if title == "Chat":
                    title = _title_from_name(member)
                check_size(zf.getinfo(member).file_size, path.name)  # refuse before unpacking anything
                with zf.open(member) as handle:  # read line by line, never the whole file at once
                    return parse_text(iter_lines(handle, path.name), title=title, date_order=date_order)
        check_size(path.stat().st_size, path.name)
        with open(path, "rb") as handle:
            return parse_text(iter_lines(handle, path.name), title=title, date_order=date_order)


PARSER = WhatsAppParser()
