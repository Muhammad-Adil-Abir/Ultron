"""Finds and removes secrets. Used for logs, audit records and as a check before any AI sees text."""

import re
import threading

_PATTERNS = [
    re.compile(p)
    for p in (
        r"\bgsk_[A-Za-z0-9]{16,}",
        r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{16,}",
        r"\bAIza[0-9A-Za-z_\-]{30,}",
        r"\bgh[pousr]_[A-Za-z0-9]{30,}",
        r"\bgithub_pat_[A-Za-z0-9_]{40,}",
        r"\bxox[abprs]-[A-Za-z0-9\-]{10,}",
        r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
        r"(?i)\bbearer\s+[A-Za-z0-9._\-]{16,}",
        r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
    )
]
# "password: value" style. Kept separate because ordinary questions about passwords must pass.
_ASSIGNMENT = re.compile(
    r"(?i)\b(pass(?:word|phrase|code)?|pwd|secret|api[_\- ]?key|access[_\- ]?token|recovery[_\- ]?key|পাসওয়ার্ড)"
    r"(\s*(?::|=|\bis\b)\s*)(['\"]?)([^\s'\"]{6,})\3"
)
_ORDINARY = re.compile(
    r"(?i)^(required|missing|invalid|incorrect|wrong|empty|correct|protected|stored|hashed|expired|"
    r"needed|optional|unknown|secure|strong|hidden|changed|reset|getpass\S*|os\.\S*|input\S*|"
    r"request\.\S*|none|null|true|false|self\.\S*|user\S*|str|string|bytes|\S*\(\S*|\S*\)|\S*\[\S*)[,.;?!]*$"
)
_known: set[str] = set()
_lock = threading.Lock()
MASK = "[removed]"


def remember_secret(value: str) -> None:
    """Exact values, such as a key just unlocked, are removed wherever they appear."""
    if len(value) >= 6:
        with _lock:
            _known.add(value)


def forget_secrets() -> None:
    with _lock:
        _known.clear()


def redact(text: str) -> str:
    with _lock:
        known = sorted(_known, key=len, reverse=True)
    for value in known:
        text = text.replace(value, MASK)
    for pattern in _PATTERNS:
        text = pattern.sub(MASK, text)
    return _ASSIGNMENT.sub(lambda m: m.group(1) + m.group(2) + MASK, text)


def contains_secret(text: str) -> bool:
    with _lock:
        if any(value in text for value in _known):
            return True
    if any(p.search(text) for p in _PATTERNS):
        return True
    return any(not _ORDINARY.match(m.group(4)) for m in _ASSIGNMENT.finditer(text))
