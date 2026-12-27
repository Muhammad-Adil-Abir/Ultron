import json
import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ultron.desktop_control.actions import (
    CloseApp,
    FindFiles,
    OpenFile,
    OpenFolder,
    OpenNamed,
    OpenSettings,
    OpenWebsite,
    ShowStatus,
    Unavailable,
    WebSearch,
)
from ultron.intelligence.commands import Internal, PilotRequest, Remember, from_intent, parse
from ultron.intelligence.personality import BANGLA_SIR, Personality, spoken_text

sir = Personality("Sir")

REPLIES = [
    "Paris is the capital of France.", "Yes.", "No", "42", "Use a list. It is faster.", "```python\nprint('hi')\n```", "- one\n- two", "| a | b |\n|---|---|\n| 1 | 2 |",
    "# Title\n\nText", "Here is the code:\n```js\nlet a = 1;\n```", "Is it working?", "Great!", "e.g. this one. And that.", "Dr. Smith wrote it.", "Python 3.14 is new.",
    "প্যারিস ফ্রান্সের রাজধানী।", "হ্যাঁ।", "আপনার কোডে একটি ভুল আছে। `x` লিখুন।", "Capital holo Paris.", "\n\nHello there.", "Yes:\n1. a\n2. b", "...", "“Quoted.” She said.",
    "Visit https://example.com. It helps.", "{\"a\": 1}", "$x = 1$", "Sirius is a star.", "The word sirloin is a cut of beef.",
]


def replies():
    """200 different replies made from the shapes above."""
    out = []
    for i in range(200):
        a, b = REPLIES[i % len(REPLIES)], REPLIES[(i * 7 + 3) % len(REPLIES)]
        out.append(a if i < len(REPLIES) else f"{a}\n\n{b}")
    return out


@pytest.mark.tid("T-14")
@pytest.mark.parametrize("text", replies())
def test_every_reply_addresses_the_user(text):
    done = sir.ensure_address(text)
    assert re.search(r"\bSir\b", done) or BANGLA_SIR in done
    for block in re.findall(r"```.*?```|`[^`]+`", text, re.S):
        assert block in done, "code must not change"
    assert sir.ensure_address(done) == done


@pytest.mark.tid("T-14")
@settings(max_examples=300, deadline=None)
@given(st.text(min_size=1, max_size=300))
def test_address_never_breaks_on_strange_text(text):
    done = sir.ensure_address(text)
    assert not text.strip() or sir.addressed(done)


@pytest.mark.tid("T-14")
def test_other_forms_of_address_and_speech():
    boss = Personality("Boss")
    assert boss.localise("Good morning, Sir. Sirius is a star.") == "Good morning, Boss. Sirius is a star."
    assert "Boss" in boss.ensure_address("Yes.")
    assert boss.localise("Sir, yes Sir") == "Boss, yes Boss"
    spoken = spoken_text("Here, Sir: **bold** `x` [link](https://a.b)\n```py\ncode\n```\n| a |\n- item [1] https://x.y/z")
    assert "code" not in spoken and "http" not in spoken and "*" not in spoken and "[1]" not in spoken and "Sir" in spoken
    assert len(spoken_text("A sentence here. " * 200)) <= 900


CASES = [
    ("open chrome", OpenNamed(name="chrome")), ("Hey Ultron, please open Notepad for me", OpenNamed(name="Notepad")), ("ULTRON open vs code now", OpenNamed(name="vs code")),
    ("open my RAWHIDE project", OpenNamed(name="RAWHIDE project")), ("open github.com", OpenWebsite(address="github.com")),
    ("open youtube", OpenWebsite(address="https://www.youtube.com/")), ("open youtube and search python tutorial", WebSearch(site="youtube", query="python tutorial")),
    ("search google for best laptop", WebSearch(site="google", query="best laptop")), ("google weather in dhaka", WebSearch(site="google", query="weather in dhaka")),
    ("find my latest database backup", FindFiles(query="database backup", newest=True)), ("find invoice.pdf", FindFiles(query="invoice.pdf")),
    ("close notepad", CloseApp(name="notepad")), ("show system status", ShowStatus()), ("what is the ram usage", ShowStatus()),
    ("open bluetooth settings", OpenSettings(page="bluetooth")), (r"open C:\Users\Me\notes.txt", OpenFile(path=r"C:\Users\Me\notes.txt")),
    (r"open D:\Projects", OpenFolder(path=r"D:\Projects")), ("delete all my files", Unavailable(what="Deleting files or folders")),
    ("format the usb drive", Unavailable(what="Formatting a drive")), ("run a command in powershell", Unavailable(what="Running terminal commands")),
    ("install chrome", Unavailable(what="Installing or removing programs")), ("disable windows defender", Unavailable(what="Changing Windows security")),
    ("shut down the computer", Unavailable(what="Shutting down or restarting Windows")), ("buy a laptop", Unavailable(what="Payments and purchases")),
    ("send an email to Karim", Unavailable(what="Sending messages")), ("switch to local mode", Internal("local_mode")), ("use cloud ai", Internal("cloud_mode")),
    ("lock the vault", Internal("lock")), ("stop listening", Internal("stop_listening")), ("remember that I like tea", Remember("I like tea")),
    ("ক্রোম খোলো", OpenNamed(name="chrome")), ("ইউটিউব খুলুন", OpenWebsite(address="https://www.youtube.com/")), ("chrome open koro", OpenNamed(name="chrome")),
    ("গুগলে আবহাওয়া খোঁজো", WebSearch(site="google", query="আবহাওয়া")), ("Pilot: open notepad, then open github.com", PilotRequest(("open notepad", "open github.com"))),
]
TALK = [
    "what is the capital of France", "how do I open a jar", "why is the sky blue", "explain recursion", "open question: is time real?\nsecond line", "tell me a joke",
    "can you review this code", "show me how to write a loop in Python", "I closed the deal today", "what does it mean to run a business", "delete is a keyword in C++, explain",
    "পাইথন কী", "ami valo achi", "is it safe to format text with HTML", "Remember", "how can I install Python", "should I buy a laptop",
]


@pytest.mark.tid("T-28", "T-36")
@pytest.mark.parametrize(("text", "want"), CASES, ids=[c[0] for c in CASES])
def test_commands(text, want):
    assert parse(text) == want


@pytest.mark.tid("T-28")
@pytest.mark.parametrize("text", TALK)
def test_conversation_is_not_a_command(text):
    assert parse(text) is None


@pytest.mark.tid("T-38")
def test_ai_can_only_fill_in_listed_actions_the_user_mentioned():
    assert from_intent({"action": "open_app", "target": "Spotify"}, "fire up spotify for me") == OpenNamed(name="Spotify")
    for data in ({"action": "open_app", "target": "powershell"}, {"action": "run", "target": "spotify"}, {"action": "delete", "target": "spotify"},
                 {"action": "open_website", "target": "spotify and more"}, {"action": "none", "target": "spotify"}, {}, {"action": "open_app", "target": ""}):
        assert from_intent(data, "fire up spotify for me") is None, json.dumps(data)


@settings(max_examples=400, deadline=None)
@given(st.text(max_size=600))
def test_parser_never_fails(text):
    parse(text)
