import json
import re
from pathlib import Path

from PIL import Image

from chatwrapped.cli import main
from chatwrapped.demo import generate, write_demo_zip
from chatwrapped.png import emoji_supported

FIX = Path(__file__).parent / "fixtures"
REMOTE = re.compile(r"""(?:https?:)?//[a-z0-9]|url\(|@import|<link|<img|<iframe|src=""", re.I)


def test_demo_zip_to_story_and_cards(tmp_path, capsys):
    export = write_demo_zip(tmp_path / "WhatsApp Chat - Pizza Friday Crew.zip")
    out = tmp_path / "out"
    assert main([str(export), "--no-open", "--json", "-o", str(out)]) == 0

    html = (out / "story.html").read_text(encoding="utf-8")
    assert "Who actually carries this chat?" in html
    assert "Content-Security-Policy" in html and "default-src 'none'" in html
    assert not REMOTE.search(html), "the story must not reference anything outside itself"

    pngs = sorted((out / "cards").glob("*.png"))
    html_cards = html.count('<section class="card"')
    assert html_cards >= 10
    assert len(pngs) == html_cards - (0 if emoji_supported() else 1)
    assert pngs[0].name == "01-intro.png"
    for png in pngs:
        with Image.open(png) as im:
            assert im.size == (1080, 1920)

    stats = json.loads((out / "stats.json").read_text(encoding="utf-8"))
    assert stats["title"] == "Pizza Friday Crew"
    assert stats["messages"][0]["name"] == "Maya"
    printed = capsys.readouterr().out
    assert "The Carry" in printed and "Maya" in printed and "Nothing was uploaded" in printed


def test_demo_is_deterministic():
    assert generate() == generate()


def test_anonymize_flag_keeps_names_out_of_every_output(tmp_path, capsys):
    export = write_demo_zip(tmp_path / "WhatsApp Chat - Pizza Friday Crew.zip")
    out = tmp_path / "out"
    assert main([str(export), "--anonymize", "--no-open", "--json", "--no-png", "-o", str(out)]) == 0
    text = (out / "story.html").read_text(encoding="utf-8") + (out / "stats.json").read_text(encoding="utf-8")
    text += capsys.readouterr().out
    for real in ("Maya", "Dev", "Priya", "Sam", "Leo", "Pizza", "pizza"):
        assert not re.search(rf"\\b{real}\\b", text)
    assert "Person A" in text


def test_instagram_end_to_end(tmp_path):
    out = tmp_path / "out"
    assert main([str(FIX / "instagram_message_1.json"), "--no-open", "--no-png", "-o", str(out)]) == 0
    html = (out / "story.html").read_text(encoding="utf-8")
    assert "José García" in html and "Ã" not in html
    assert not (out / "cards").exists()


def test_rename(tmp_path, capsys):
    export = write_demo_zip(tmp_path / "WhatsApp Chat - Pizza Friday Crew.zip")
    out = tmp_path / "out"
    args = [str(export), "--no-open", "--no-png", "-o", str(out)]
    assert main(args + ["--rename", "Maya=Mayonnaise"]) == 0
    assert "Mayonnaise" in (out / "story.html").read_text(encoding="utf-8")
    assert main(args + ["--rename", "Nobody=X"]) == 1
    assert "nobody in this chat is called" in capsys.readouterr().err


def test_errors_are_plain_english_not_tracebacks(tmp_path, capsys):
    assert main([str(tmp_path / "missing.zip"), "--no-open"]) == 1
    err = capsys.readouterr().err
    assert "can't find" in err and "Traceback" not in err

    assert main(["--no-open"]) == 1
    assert "chatwrapped --demo" in capsys.readouterr().err

    assert main([str(FIX / "whatsapp_android_known.txt"), "--year", "1999", "--no-open", "-o", str(tmp_path / "o")]) == 1
    assert "no messages from 1999" in capsys.readouterr().err
