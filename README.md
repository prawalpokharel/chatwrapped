# chatwrapped

**Find out who actually carries your group chat.** Turn a WhatsApp or Instagram chat export into a Wrapped-style story and shareable cards. It runs entirely on your own computer.

```bash
pipx install git+https://github.com/prawalpokharel/chatwrapped
```

```bash
chatwrapped --demo
```

![chatwrapped running on an example chat: the command is typed, then the story cards flip by](docs/demo.gif)

![Four of the cards chatwrapped makes](docs/cards.png)

`--demo` runs on a made-up group chat, so you can see it work before exporting anything. For your own chat, give it the export file:

```bash
chatwrapped "WhatsApp Chat - Friends.zip"
```

It opens a swipeable story in your browser and saves every card as a 1080x1920 PNG, ready for Stories or Reels.

## Your chats never leave your computer

- No uploads, no accounts, no tracking, no cloud services. The tool never opens a network connection.
- The story is one HTML file that loads nothing from the internet. Your browser is told to block it from trying.
- Phone numbers and email addresses that stand in for a name, or sit inside a name, a group's title or the `--quote` text, are masked (`Phone ••09`). Any run of seven or more digits counts, so a long date in a title is shortened too. `--show-numbers` turns that off.
- The cards show the names in your chat and, on one card, your most used words. Look them over before you post them.

### Posting the cards: `--anonymize`

```bash
chatwrapped "WhatsApp Chat - Friends.zip" --anonymize
```

- Every name becomes "Person A", "Person B", and the chat's title becomes "Our group chat".
- Nothing that comes from what people wrote is shown: no top words, no message quote, in the story, the PNGs or `stats.json`. Only emoji and numbers remain, and an emoji has to be on Unicode's standard list to count. Letters dressed up as emoji (circled letters, letter buttons, invisible tag characters) are dropped, country flags, which are made of letter pairs, are all shown as one plain flag, and digit keycaps are not counted. Names hide inside messages in too many ways (nicknames, other alphabets, people who are mentioned but never write) for a word filter to be trusted, so the words are left out altogether.
- Files from an earlier run in the same folder are removed first, so an old card with real names can't sit next to the new ones. A file is removed only if it is still exactly what chatwrapped wrote (it keeps a checksum of each). It never overwrites a file it didn't write or one you changed since. If one is in the way, or the folder holds a `stats.json` or card images it can't account for, it stops and asks you to pick another folder.

## How to export a chat

### WhatsApp

1. Open the chat, tap its name at the top (on Android: the three dots, then **More**).
2. Tap **Export chat**, then **Without media**.
3. Send the file to your computer (AirDrop, email, Drive) and run `chatwrapped` on the `.zip` or `.txt`.

### Instagram

1. In the app open your profile, then the menu, then **Accounts Center > Your information and permissions > Export your information** (some versions of the app still call it **Download your information**).
2. Tap **Create export**, pick your profile, choose **Export to device**, then customise it: select only **Messages** and set the format to **JSON**.
3. Instagram emails you when the file is ready. Download the `.zip` and run `chatwrapped` on it. Add `--chat "name"` to pick a conversation.

Meta renames these menus often. These steps were last checked in December 2026 against several third-party guides, because Meta's own help page could not be loaded. End-to-end encrypted chats may be missing from this export.

### iMessage (Mac only)

Run `chatwrapped imessage --chat "name or number"`. macOS will block this until you allow your terminal app under **System Settings > Privacy & Security > Full Disk Access**. The tool tells you so if that is the problem.

## What you get

| Card | What it answers |
| --- | --- |
| The Carry | Who sends the most messages |
| The Icebreaker | Who texts first after the chat goes quiet |
| Speed Demon | Who replies fastest |
| Peak Chaos | The busiest day and the busiest hour |
| Unbreakable | The longest streak of days without silence |
| Love Language | The top emojis |
| Say It Again | The most used words, with filler words removed (not with `--anonymize`) |
| The Essay | Who wrote the longest message (add `--quote` to show how it starts) |
| Night Owl | Who sends the biggest share of their messages between midnight and 5 AM |
| Radio Silence | The longest the whole chat went quiet. It names nobody |
| The Ghost | Who went quiet while the chat carried on without them |
| The Awards | All the winners on one card |

A card that names a person only appears when there is a clear winner. See the next section.

Files are saved in a `chatwrapped-out` folder next to where you ran the command:

```text
chatwrapped-out/
  story.html        the swipeable story (tap, swipe or use the arrow keys)
  cards/01-intro.png ... 13-awards.png
```

## How the numbers are counted

- A **conversation** starts with any message sent after 6 hours of silence (`--gap-hours`). Whoever sends it "texted first".
- A **reply** is the first message from someone after another person's message. If that person sent several messages in a row, the wait counts from the first of them, so double-texting does not make the other side look faster. Replies that come after the chat has gone quiet start a new conversation and are left out.
- **Reply time** per person is the median: half their replies were faster, half slower.
- **Late night** is midnight to 5 AM.
- A **disappearance** is the time between two of one person's messages. It only counts if it lasted at least 3 days and the others sent at least 20 messages meanwhile.
- System lines (joins, leaves, deleted messages, likes and reactions) are not counted. Photos, voice notes, polls and shared locations count as messages but not as words.

Nobody gets a title from a fluke. An award is left out when there is too little to go on or the top two are close:

| Award | Needs | Lead over the next person |
| --- | --- | --- |
| The Carry | 20 messages in the chat | 5% more messages (otherwise the card says it's a tie) |
| The Icebreaker | 5 conversations, 3 started by the winner | 20% more, and at least 2 more |
| Speed Demon | 10 replies per person, two people with that many | median at most 80% of the next |
| Night Owl | 20 messages per person, 5 of the winner's late at night | share 25% higher |
| The Ghost | 3 days away, 20 messages missed | 10% longer |

### Which clock the times use

- **WhatsApp** exports hold the time as the exporting phone showed it, with no timezone. The cards use those times as written.
- **Instagram** and **iMessage** store exact moments, which have to be turned into a local time. By default that is this computer's timezone. Use `--timezone Asia/Kathmandu` (or any other zone name) to choose.
- Every run prints which clock was used, and the cards that mention hours (Peak Chaos, Night Owl) say it too.

## Options

```text
chatwrapped EXPORT [options]

  --anonymize        for posting: label names, show nothing people wrote
  --quote            show the start of the longest message on its card
  --show-numbers     show phone numbers and emails in full, not masked
  --year 2026        only count one year
  --chat "name"      Instagram and iMessage: which conversation to use
  --rename OLD=NEW   show a different name for someone (repeatable)
  --timezone ZONE    Instagram and iMessage: timezone for message times
  -o, --out FOLDER   where to save (default: chatwrapped-out)
  --json             also save the raw numbers as stats.json
  --no-open          don't open the browser
  --no-png           skip the PNG cards
  --gap-hours 6      how much silence ends a conversation
  --date-order dmy   WhatsApp: force day-first (dmy) or month-first (mdy) dates
  --demo             run on a built-in made-up chat
```

## Never used a terminal?

1. Install Python from [python.org](https://www.python.org/downloads/), then open Terminal (Mac) or PowerShell (Windows).
2. Install pipx, then chatwrapped. On a Mac:

   ```bash
   python3 -m pip install --user pipx
   python3 -m pipx ensurepath
   ```

   On Windows:

   ```powershell
   py -m pip install --user pipx
   py -m pipx ensurepath
   ```

   Close and reopen the terminal, then run `pipx install git+https://github.com/prawalpokharel/chatwrapped`.
3. Type `chatwrapped ` (with a space), drag your exported file into the window, and press Enter.

## Good to know

- WhatsApp exports from iPhone and Android are both supported, in many phone languages, with day-first, month-first and year-first dates and 12- or 24-hour clocks.
- If a chat's dates could be read both ways (every day is 12 or lower), the tool uses the whole chat to decide: dates must stay in time order, and the day changes more often than the month. If that still doesn't settle it, it tells you which reading it used and how to switch with `--date-order`.
- A sender whose name contains a colon ("Dr. Strange: MD") is recognised once they have sent three different messages.
- PNG cards use fonts already on your computer. Names in scripts whose letters join (Devanagari, Arabic) may look unjoined in the PNGs on a standard install. The HTML story draws them correctly. On a system with no colour emoji font, the PNGs leave emoji out.
- iMessage knows phone numbers, not contact names. Use `--rename "+15551234=Sam"` to give someone a name.
- Files with more than 150 MB of chat text are refused before they are read, and a single message is read up to 100,000 characters. A normal chat is a few MB and takes seconds. Right at the limit (about 3 million messages) expect several minutes and more than 1 GB of memory. On the test Mac that was 5 to 12 minutes and 1.2 GB. Past the first few seconds the tool prints what it is doing.
- Not yet tested on Windows.

## Development

```bash
git clone https://github.com/prawalpokharel/chatwrapped && cd chatwrapped
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[test]"
pytest
chatwrapped "examples/WhatsApp Chat - Pizza Friday Crew.zip"
```

Parsers are plugins: each one lives in `src/chatwrapped/parsers/` and offers `sniff(path)` and `parse(path)`. To add a new chat app, write one module and add it to the `PARSERS` list. All fixture chats under `tests/fixtures/` and `examples/` are invented.

## Licence

MIT. The list of emoji in `src/chatwrapped/_emoji_data.py` is built from Unicode's `emoji-test.txt` and is used under the Unicode License v3 (`LICENSES/Unicode-3.0.txt`).
