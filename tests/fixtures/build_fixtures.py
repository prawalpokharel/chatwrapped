"""Rebuild the synthetic fixture chats. Every name and message is invented.

    python tests/fixtures/build_fixtures.py
"""

import json
from pathlib import Path

HERE = Path(__file__).parent
LRM, NNBSP = "‎", " "

# Android, day-first, 24-hour. The stats tests know the right answer for every number here.
KNOWN = """\
01/03/2026, 09:00 - Messages and calls are end-to-end encrypted. Only people in this chat can read, listen to, or share them. Learn more.
01/03/2026, 09:00 - Ana created group "Trip"
01/03/2026, 09:00 - Ana: good morning \U0001F602
01/03/2026, 09:01 - Ben: morning \U0001F602\U0001F602
01/03/2026, 09:05 - Ana: coffee later?
01/03/2026, 09:06 - Cy: <Media omitted>
01/03/2026, 20:00 - Ben: coffee was great coffee
01/03/2026, 20:03 - Ana: yes ❤️
02/03/2026, 01:30 - Cy: anyone awake
02/03/2026, 01:31 - Cy: I cannot sleep
02/03/2026, 01:40 - Ben: go to bed \U0001F602
03/03/2026, 12:00 - Ana: lunch?
03/03/2026, 12:02 - Ben: This is a much longer message
that continues on a second line with many extra words in it
05/03/2026, 12:00 - Ana: hello?
05/03/2026, 12:00 - Ben left
"""

# iOS, month-first, 12-hour with the narrow no-break space Apple puts before AM/PM.
IOS = f"""\
[12/30/25, 11:58:01{NNBSP}PM] Weekend Plans: {LRM}Messages and calls are end-to-end encrypted. Only people in this chat can read, listen to, or share them.
[12/30/25, 11:58:01{NNBSP}PM] Maya: {LRM}Maya created group “Weekend Plans”
[12/30/25, 11:59:10{NNBSP}PM] Maya: who is in for saturday?
[12/31/25, 12:00:05{NNBSP}AM] Dev: me \U0001F64B\U0001F3FD
{LRM}[12/31/25, 9:15:42{NNBSP}AM] Dev: {LRM}image omitted
[12/31/25, 9:16:00{NNBSP}AM] Maya: I added you to the list
[12/31/25, 12:30:00{NNBSP}PM] Dev: bring:
- snacks
- the speaker
[1/1/26, 12:00:01{NNBSP}AM] Maya: happy new year \U0001F389 {LRM}<This message was edited>
[1/1/26, 12:01:00{NNBSP}AM] Dev: {LRM}This message was deleted.
[1/1/26, 12:02:00{NNBSP}AM] Dev: {LRM}<attached: 00000012-PHOTO-2026-01-01-00-02-00.jpg>
"""

# Android, German phone: dots in the date, 2-digit year, localized media line.
GERMAN = """\
31.12.25, 21:41 - Nachrichten und Anrufe sind Ende-zu-Ende-verschlüsselt. Niemand außerhalb dieses Chats kann sie lesen.
31.12.25, 21:41 - Jürgen: Wo seid ihr?
31.12.25, 21:43 - Lena: Gleich da \U0001F605
31.12.25, 21:44 - Lena: <Medien ausgeschlossen>
01.01.26, 00:00 - Jürgen: Frohes Neues!
"""

# Year-first with dashes and no comma, as some regions export it.
ISO = """\
2026-02-13 08:05 - Kim: morning
2026-02-13 08:06 - Lee: hey
2026-02-14 22:10 - Kim: night
"""

# Month-first where no day is above 12, so only the time order gives it away.
AMBIGUOUS = """\
1/5/26, 10:00 AM - Kim: one
2/3/26, 10:00 AM - Lee: two
3/1/26, 10:00 AM - Kim: three
"""


# A two-person chat named after one of them, full of lines that look like group events.
ONE_TO_ONE = """\
12/03/2025, 21:04 - Noor: hey
12/03/2025, 21:05 - Eli: yo
12/03/2025, 21:06 - Noor: then he left
12/03/2025, 21:07 - Noor: I added sugar to it
12/03/2025, 21:08 - Eli: nice
12/03/2025, 21:09 - Noor: we joined
12/03/2025, 21:10 - Noor: This message was deleted
"""

# For --anonymize: names turn up inside messages as possessives, nicknames and stretched spellings.
NAMES_IN_TEXT = """\
14/02/2026, 10:00 - Zelda Fitzgerald: morning Omar
14/02/2026, 10:01 - Omar Haddad: zelda's cake was amazing
14/02/2026, 10:02 - Omar Haddad: zelda's cake again please
14/02/2026, 10:03 - Zelda Fitzgerald: omar stop
14/02/2026, 10:04 - Omar Haddad: zel you know zelda's cake wins
14/02/2026, 10:05 - Omar Haddad: zel zel zel
14/02/2026, 10:06 - Zelda Fitzgerald: Zeldaaa is busy, ask the Haddads
14/02/2026, 10:07 - Omar Haddad: cake cake cake
14/02/2026, 10:08 - Zelda Fitzgerald: Dear Omar Haddad, this is Zelda Fitzgerald writing a very long message so that it becomes the longest one in the whole chat and would be quoted on a card.
"""

# US phone, every day 12 or lower and every reading in time order. Only the
# pattern (the second number moves, the first does not) says month-first.
US_ONE_MONTH = """\
3/1/25, 9:00 AM - Kim: hi
3/1/25, 9:01 AM - Lee: yo
3/5/25, 9:02 AM - Kim: ok then
3/12/25, 9:02 AM - Lee: ok then
"""

# One day only: nothing in the chat can settle it, so the user must be told.
ONE_DAY = """\
03/04/2025, 09:00 - Kim: hi
03/04/2025, 09:01 - Lee: yo
"""

COLON_NAMES = """\
[12/03/2025, 21:04:11] Dr. Strange: MD: hello there
[12/03/2025, 21:05:11] Mom ❤️: note: buy milk
[12/03/2025, 21:06:11] Dr. Strange: MD: are you coming
[12/03/2025, 21:07:11] Mom ❤️: call me
[12/03/2025, 21:08:11] Dr. Strange: MD: ok
[12/03/2025, 21:09:11] Mom ❤️: love you ❤
"""

FRENCH_IOS = f"""\
[01/03/2025 09:00:00] Chloé: salut
[01/03/2025 09:04:00] Hugo: {LRM}image absente
[01/03/2025 09:05:00] Hugo: {LRM}vidéo absente
[01/03/2025 09:06:00] Chloé: {LRM}GIF omis
[01/03/2025 09:07:00] Chloé: la photo est absente du dossier
"""

KOREAN = """\
2025. 3. 1. 오전 9:00 - Mina: 안녕
2025. 3. 1. 오후 9:04 - Joon: <미디어 파일 제외됨>
2025. 3. 2. 오전 12:05 - Mina: 잘 자
"""


def insta(text: str) -> str:
    """Encode text the broken way Instagram exports do."""
    return text.encode("utf-8").decode("latin-1")


T0 = 1767225600000  # 2026-01-01 00:00:00 UTC
INSTAGRAM = {
    "participants": [{"name": insta("José García")}, {"name": "Mina"}],
    "messages": [  # newest first, like the real export
        {"sender_name": "Mina", "timestamp_ms": T0 + 3 * 3600_000, "content": insta("Liked a message")},
        {"sender_name": insta("José García"), "timestamp_ms": T0 + 2 * 3600_000 + 60_000,
         "content": insta("mañana café? ☕")},
        {"sender_name": "Mina", "timestamp_ms": T0 + 2 * 3600_000, "photos": [{"uri": "photos/1.jpg"}]},
        {"sender_name": "Mina", "timestamp_ms": T0 + 3600_000 + 30_000,
         "content": insta("Reacted ❤️ to your message")},
        {"sender_name": "Mina", "timestamp_ms": T0 + 3600_000, "content": insta("jajaja \U0001F602\U0001F602")},
        {"sender_name": insta("José García"), "timestamp_ms": T0 + 60_000,
         "content": "JosÃ© GarcÃ­a sent an attachment.", "share": {"link": "x"}},
        {"sender_name": insta("José García"), "timestamp_ms": T0, "content": insta("feliz año \U0001F389")},
    ],
    "title": insta("José García"),
    "is_still_participant": True,
    "thread_path": "inbox/josegarcia_1234567890",
}


def main():
    (HERE / "whatsapp_android_known.txt").write_text(KNOWN, encoding="utf-8")
    (HERE / "whatsapp_ios.txt").write_text(IOS, encoding="utf-8")
    (HERE / "whatsapp_android_german.txt").write_text(GERMAN, encoding="utf-8")
    (HERE / "whatsapp_iso.txt").write_text(ISO, encoding="utf-8")
    (HERE / "whatsapp_ambiguous.txt").write_text(AMBIGUOUS, encoding="utf-8")
    (HERE / "WhatsApp Chat with Noor.txt").write_text(ONE_TO_ONE, encoding="utf-8")
    (HERE / "whatsapp_names_in_text.txt").write_text(NAMES_IN_TEXT, encoding="utf-8")
    (HERE / "whatsapp_us_one_month.txt").write_text(US_ONE_MONTH, encoding="utf-8")
    (HERE / "whatsapp_one_day.txt").write_text(ONE_DAY, encoding="utf-8")
    (HERE / "whatsapp_colon_names.txt").write_text(COLON_NAMES, encoding="utf-8")
    (HERE / "whatsapp_ios_french.txt").write_text(FRENCH_IOS, encoding="utf-8")
    (HERE / "whatsapp_android_korean.txt").write_text(KOREAN, encoding="utf-8")
    # ensure_ascii=True writes Ã© escapes, exactly like Instagram does
    (HERE / "instagram_message_1.json").write_text(json.dumps(INSTAGRAM, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
