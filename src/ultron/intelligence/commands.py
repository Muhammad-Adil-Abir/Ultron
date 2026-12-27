"""Understands common commands with plain rules, so they are quick, predictable and work offline.

Only text that the user typed or spoke is ever given to this module.
"""

import re
from dataclasses import dataclass

from ultron.desktop_control.actions import (
    SETTINGS_PAGES,
    SITE_NAMES,
    SITES,
    Action,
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


@dataclass(frozen=True)
class Remember:
    text: str


@dataclass(frozen=True)
class Internal:
    """A request about ULTRON itself: local_mode, cloud_mode, auto_mode, lock, stop_listening, goodbye, hands_free, new_chat, help."""

    name: str


@dataclass(frozen=True)
class PilotRequest:
    steps: tuple[str, ...]


Command = Action | Remember | Internal | PilotRequest

NAME = re.compile(r"^\s*(?:hey|hi|ok|okay|hello)?[\s,]*(?:ultron|আলট্রন|আল্ট্রন)\b[\s,:.!\-]*", re.IGNORECASE)
POLITE = re.compile(
    r"^(?:(?:please|kindly|now|just|can you|could you|would you|will you|i want you to|i need you to|i'd like you to|"
    r"go ahead and|দয়া করে|প্লিজ)[\s,]+)+",
    re.IGNORECASE,
)
TAIL = re.compile(r"[\s,]*(?:please|for me|now|right now|sir|thanks|thank you|প্লিজ)?[\s.!?।]*$", re.IGNORECASE)
WEB = re.compile(
    r"^(?:https?://\S+|(?:[\w\-]+\.)+(?:com|org|net|io|dev|ai|edu|gov|co|bd|uk|in|info|app|me|tv|xyz|online|site|shop)"
    r"(?::\d+)?(?:/\S*)?|localhost(?::\d+)?(?:/\S*)?)$",
    re.IGNORECASE,
)
PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/|~[\\/])")
OPEN = r"(?:open|launch|start|run|show me|bring up|go to|visit)"
FILE_TYPES = r"(?:file|document|pdf|photo|picture|image|video|song|spreadsheet|backup|report|invoice|archive|zip|script|database|db)s?"
BANGLA_APPS = {
    "ক্রোম": "chrome",
    "নোটপ্যাড": "notepad",
    "ক্যালকুলেটর": "calculator",
    "ওয়ার্ড": "word",
    "এক্সেল": "excel",
    "ফায়ারফক্স": "firefox",
    "এজ": "edge",
    "পেইন্ট": "paint",
    "ভিএস কোড": "visual studio code",
}
FORBIDDEN = [
    (
        re.compile(
            r"^(?:delete|erase|wipe|remove|shred|trash|destroy)\b.*\b(?:file|folder|directory|drive|disk|usb|backup|photo|document|"
            r"everything|all my|partition|project|[a-z]:)",
            re.I,
        ),
        "Deleting files or folders",
    ),
    (
        re.compile(r"^(?:move|rename|overwrite|copy)\b.*\b(?:file|folder|directory|backup|photo|document|project)s?\b", re.I),
        "Moving, copying or renaming files",
    ),
    (re.compile(r"^format\b.*\b(?:drive|disk|usb|pendrive|partition|[a-z]:)", re.I), "Formatting a drive"),
    (re.compile(r"^(?:run|execute|type)\b.*\b(?:command|cmd|powershell|terminal|script|shell)\b", re.I), "Running terminal commands"),
    (re.compile(r"^(?:install|uninstall)\b\s+\S+", re.I), "Installing or removing programs"),
    (
        re.compile(r"^(?:shut ?down|restart|reboot|log ?off|hibernate)\b.*\b(?:pc|computer|windows|laptop|system|machine)\b", re.I),
        "Shutting down or restarting Windows",
    ),
    (
        re.compile(
            r"^(?:disable|turn off|stop|kill)\b.*\b(?:antivirus|defender|firewall|smart ?screen|smart app control|uac|security)\b", re.I
        ),
        "Changing Windows security",
    ),
    (re.compile(r"^(?:buy|purchase|pay|transfer|send money|order)\b.+", re.I), "Payments and purchases"),
    (re.compile(r"^send\b.*\b(?:email|e-mail|message|sms|whatsapp|text)\b", re.I), "Sending messages"),
]
INTERNAL = [
    (re.compile(r"^(?:switch to|use|turn on|go|enable)\s+(?:the\s+)?(?:local|offline)(?:\s+(?:ai|mode|only))*$", re.I), "local_mode"),
    (re.compile(r"^(?:go offline|work offline)$", re.I), "local_mode"),
    (re.compile(r"^(?:switch to|use|turn on|enable)\s+(?:the\s+)?(?:cloud|online)(?:\s+(?:ai|mode))*$", re.I), "cloud_mode"),
    (re.compile(r"^(?:switch to|use|turn on|enable)\s+(?:the\s+)?auto(?:matic)?(?:\s+(?:ai|mode))*$", re.I), "auto_mode"),
    (re.compile(r"^lock (?:the |my )?vault$|^lock yourself$", re.I), "lock"),
    (
        re.compile(
            r"^(?:stop listening|turn off (?:the )?(?:microphone|mic|voice(?: mode)?)|(?:hands[- ]free|voice mode) off|শোনা বন্ধ (?:করো|করুন))$",
            re.I,
        ),
        "stop_listening",
    ),
    (
        re.compile(
            r"^(?:good ?bye|bye(?: bye)?|that(?:'s| is) all|(?:ok(?:ay)?,? )?(?:thank you|thanks),? (?:that(?:'s| is) all|good ?bye|bye)|"
            r"close the popup|বিদায়|ধন্যবাদ,? বিদায়|আর কিছু না)$",
            re.I,
        ),
        "goodbye",
    ),
    (
        re.compile(r"^(?:start listening|turn on (?:the )?(?:microphone|mic|voice(?: mode)?)|(?:hands[- ]free|voice mode) on)$", re.I),
        "hands_free",
    ),
    (re.compile(r"^(?:start |open )?(?:a )?new (?:chat|conversation)$", re.I), "new_chat"),
    (re.compile(r"^(?:help|what can you do|what are you able to do)$", re.I), "help"),
]
STATUS = re.compile(
    r"^(?:(?:show|check|what(?:'s| is)|tell me)\s+)?(?:me\s+)?(?:the\s+|my\s+)?(?:system|pc|computer|cpu|ram|memory)\s*(?:and ram\s*)?"
    r"(?:status|usage|use|load)$|^how much (?:ram|memory|cpu)(?: is)?(?: being)? (?:used|in use|free|available|left)$",
    re.I,
)


def clean(text: str) -> str:
    text = NAME.sub("", text.strip())
    text = POLITE.sub("", text)
    return TAIL.sub("", text).strip().strip("\"“”'")


def _site(name: str) -> str | None:
    return SITE_NAMES.get(re.sub(r"\s+", " ", name.strip().lower()).removesuffix(".com").removeprefix("www."))


def parse(text: str) -> Command | None:
    """Return a command, or None when this is ordinary conversation."""
    if len(text) > 500 or "\n" in text.strip():
        return None
    raw = NAME.sub("", text.strip())
    if m := re.match(r"^(?:please\s+)?(?:remember|note|মনে রেখো|মনে রাখো|মনে রাখুন)(?:\s+that|\s+this|\s+যে)?[\s:,]+(.{4,})$", raw, re.I):
        return Remember(m.group(1).strip())
    if m := re.match(r"^(?:pilot|run a pilot plan|make a pilot plan)\s*[:,\-]\s*(.+)$", raw, re.I):
        steps = [s for s in re.split(r"\s*(?:;|,?\s*\band then\b|,?\s*\bthen\b|\.\s+)\s*", m.group(1)) if s.strip(" .")]
        return PilotRequest(tuple(s.strip(" .") for s in steps))
    said = clean(text)
    if not said:
        return None
    for pattern, name in INTERNAL:
        if pattern.match(said):
            return Internal(name)
    if STATUS.match(said):
        return ShowStatus()
    for pattern, what in FORBIDDEN:
        if pattern.match(said):
            return Unavailable(what=what)
    return _web(said) or _find(said) or _windows(said) or _open(said) or _bangla(said)


def _web(said: str) -> Action | None:
    m = re.match(rf"^{OPEN}\s+(.+?)\s+(?:and|then|to)\s+(?:search|look|find|play)\s*(?:for|up)?\s+(.+)$", said, re.I)
    if m and (site := _site(m.group(1))):
        return WebSearch(site=site, query=m.group(2))
    m = re.match(r"^(?:search|look up)\s+(?:on\s+)?(.+?)\s+for\s+(.+)$", said, re.I)
    if m:
        if site := _site(m.group(1).removeprefix("the ")):
            return WebSearch(site=site, query=m.group(2))
        if m.group(1).lower() in ("web", "the web", "internet", "the internet", "online"):
            return WebSearch(site="google", query=m.group(2))
    m = re.match(r"^(?:search|look|find|google)\s+(?:for\s+|up\s+)?(.+?)\s+(?:on|in|at|using)\s+(.+)$", said, re.I)
    if m and (site := _site(m.group(2))):
        return WebSearch(site=site, query=m.group(1))
    m = re.match(r"^(?:google|search the web for|search online for|search the internet for)\s+(.+)$", said, re.I)
    return WebSearch(site="google", query=m.group(1)) if m else None


def _find(said: str) -> Action | None:
    m = re.match(
        r"^(?:find|locate|where is|where are|show me|search for|get)\s+(?:my\s+|the\s+|all\s+)*(latest|newest|most recent|last|recent)\s+(.+)$",
        said,
        re.I,
    )
    if m:
        return FindFiles(query=_file_words(m.group(2)), newest=True)
    m = re.match(
        rf"^(?:find|locate|search for)\s+(?:my\s+|the\s+|a\s+|all\s+)*(?:{FILE_TYPES}\s+(?:called|named|about|with|for)\s+)(.+)$",
        said,
        re.I,
    )
    if m:
        return FindFiles(query=m.group(1))
    m = re.match(rf"^(?:find|locate|search for|where is)\s+(?:my\s+|the\s+|all\s+)*(.+?\b{FILE_TYPES})$", said, re.I)
    if m:
        return FindFiles(query=_file_words(m.group(1)))
    m = re.match(r"^(?:find|locate)\s+(?:my\s+)?(\S+\.\w{2,5})$", said, re.I)
    return FindFiles(query=m.group(1)) if m else None


def _file_words(text: str) -> str:
    return re.sub(r"\b(?:files?|documents?)\b", "", text, flags=re.I).strip() or text


def _windows(said: str) -> Action | None:
    m = re.match(rf"^{OPEN}\s+(?:the\s+|my\s+)?(?:windows\s+)?(.*?)\s*settings$", said, re.I)
    if m:
        page = m.group(1).lower().strip()
        if page in SETTINGS_PAGES or not page:
            return OpenSettings(page=page)
    m = re.match(r"^(?:close|quit|exit)\s+(?:the\s+|my\s+)?(.+?)(?:\s+(?:app|application|program|window))?$", said, re.I)
    if m and len(m.group(1).split()) <= 5:
        return CloseApp(name=m.group(1))
    return None


def _open(said: str) -> Action | None:
    m = re.match(rf"^{OPEN}\s+(.+)$", said, re.I)
    if not m:
        return None
    rest = m.group(1).strip().strip("\"“”'")
    verb = said.split()[0].lower()
    bare = re.sub(r"^(?:this|the|my|a)\s+", "", rest, flags=re.I)
    bare = re.sub(r"^(?:website|web site|site|page|link|url|address)[\s:]+", "", bare, flags=re.I)
    if WEB.match(bare):
        return OpenWebsite(address=bare)
    if PATH.match(bare):
        last = re.split(r"[\\/]", bare.rstrip("\\/"))[-1]
        return OpenFile(path=bare) if re.search(r"\.\w{1,5}$", last) else OpenFolder(path=bare)
    if site := _site(bare):
        return OpenWebsite(address=SITES[site][1])
    if verb in ("show", "bring", "go", "visit", "run") and len(bare.split()) > 3:
        return None  # "show me how to ..." is a question, not a command
    if re.match(
        r"^(?:how|why|what|when|where|who|which|an? example|examples?|the difference|with|by|from|up|writing|explaining)\b", bare, re.I
    ):
        return None
    if len(bare.split()) > 7:
        return None
    return OpenNamed(name=re.sub(r"\s+(?:app|application|program|folder|directory)$", "", bare, flags=re.I) or bare)


def _bangla(said: str) -> Action | None:
    open_word = r"(?:খোলো|খুলুন|খোল|খুলো|ওপেন করো|ওপেন করুন|চালু করো|চালু করুন|open koro|open korun|khulo|kholo|khulun|chalu koro)"
    m = re.match(rf"^(.+?)(?:টা|টি)?\s+{open_word}$", said, re.I)
    if m:
        name = BANGLA_APPS.get(m.group(1).strip(), m.group(1).strip())
        if WEB.match(name):
            return OpenWebsite(address=name)
        if site := _site(name):
            return OpenWebsite(address=SITES[site][1])
        return OpenNamed(name=name)
    m = re.match(
        r"^(ইউটিউবে|গুগলে|youtube e|google e|youtube-e|google-e)\s+(.+?)\s+(?:খোঁজো|খুঁজুন|সার্চ করো|সার্চ করুন|search koro|search korun|khojo)$",
        said,
        re.I,
    )
    if m:
        return WebSearch(site="youtube" if m.group(1).lower().startswith(("ইউ", "you")) else "google", query=m.group(2))
    return None


ASKS_FOR_ACTION = re.compile(rf"^(?:{OPEN}|play|pull up|fire up|load|take me to|get me)\b", re.I)


def might_be_action(text: str) -> bool:
    """Short, command-like text that no rule matched. The AI may then fill in one of the listed actions."""
    said = clean(text)
    return bool(ASKS_FOR_ACTION.match(said)) and len(said.split()) <= 14 and "?" not in text


INTENT_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["open_app", "open_website", "web_search", "find_files", "none"]},
        "target": {"type": "string", "maxLength": 200},
    },
    "required": ["action", "target"],
    "additionalProperties": False,
}
INTENT_PROMPT = (
    'Decide which single desktop action the user\'s request asks for. Answer only with JSON: {"action": ..., "target": ...}. '
    "Actions: open_app (target is the program name), open_website (target is the address), web_search (target is the search words), "
    "find_files (target is the file description), none (it is a question or conversation)."
)


def from_intent(data: dict[str, object], original: str) -> Action | None:
    """Accept the AI's answer only when it is a listed action about something the user really mentioned."""
    target = str(data.get("target", "")).strip()[:200]
    words = set(re.findall(r"\w{3,}", target.lower()))
    if not target or not words & set(re.findall(r"\w{3,}", original.lower())):
        return None
    match data.get("action"):
        case "open_app":
            return OpenNamed(name=target)
        case "open_website":
            return OpenWebsite(address=target) if WEB.match(target) else None
        case "web_search":
            return WebSearch(site="google", query=target)
        case "find_files":
            return FindFiles(query=target)
    return None
