"""Checks what a request really points at: shortcuts, disguised names, unsafe file types and web addresses."""

import ipaddress
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from urllib.parse import quote, urlsplit, urlunsplit

from ultron.core.errors import ActionRefused
from ultron.desktop_control.actions import SITES, WebSearch

RUNS_CODE = {
    ".exe",
    ".msi",
    ".msix",
    ".appx",
    ".com",
    ".scr",
    ".pif",
    ".cpl",
    ".bat",
    ".cmd",
    ".ps1",
    ".psm1",
    ".vbs",
    ".vbe",
    ".js",
    ".jse",
    ".wsf",
    ".wsh",
    ".hta",
    ".jar",
    ".reg",
    ".inf",
    ".msc",
    ".lnk",
    ".url",
    ".scf",
    ".dll",
    ".sys",
    ".gadget",
    ".application",
    ".appref-ms",
    ".iso",
    ".img",
    ".vhd",
    ".vhdx",
    ".py",
    ".pyw",
    ".sh",
    ".chm",
    ".settingcontent-ms",
    ".library-ms",
    ".search-ms",
}
MACRO = {".docm", ".dotm", ".xlsm", ".xltm", ".xlam", ".pptm", ".potm", ".ppam", ".xll", ".one"}
HIDDEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\u00ad]")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class Target:
    """A checked target. `value` is exactly what will be opened and exactly what the user sees."""

    kind: str  # app | folder | file | website | settings
    value: str
    label: str
    key: str  # what a remembered permission covers
    sensitive: bool = False
    warnings: tuple[str, ...] = field(default=())


def name_warnings(name: str) -> list[str]:
    found = []
    if HIDDEN.search(name) or CONTROL.search(name):
        found.append("The name contains hidden characters, which can disguise the real file type.")
    parts = name.lower().rstrip(" .").split(".")
    if len(parts) > 2 and f".{parts[-1]}" in RUNS_CODE and 2 <= len(parts[-2]) <= 5:
        found.append(f"The name looks like a .{parts[-2]} file, but it is really a .{parts[-1]} program.")
    scripts = {unicodedata.name(ch, "?").split()[0] for ch in name if ch.isalpha()}
    if "LATIN" in scripts and scripts & {"CYRILLIC", "GREEK"}:
        found.append("The name mixes look-alike letters from different alphabets.")
    if name != name.rstrip(" .") or "   " in name:
        found.append("The name has unusual spaces or dots.")
    return found


def visible(text: str) -> str:
    """Show hidden characters instead of letting them reorder the text on screen."""
    return CONTROL.sub("�", HIDDEN.sub("�", text))


def check_path(text: str, *, resolved: Path | None = None) -> Target:
    if CONTROL.search(text):
        raise ActionRefused("That path contains hidden control characters, Sir, so I refused it.")
    if text.startswith(("\\\\", "//")):
        raise ActionRefused("That is a network location, Sir. I only open files and folders on this PC.")
    if "::" in text or re.match(r"^\\\\[.?]\\", text):
        raise ActionRefused("That is a special system path, Sir, so I refused it.")
    path = (resolved or Path(text).expanduser()).resolve()
    if ":" in (path.as_posix()[2:] if PureWindowsPath(text).drive else path.as_posix()):
        raise ActionRefused("That path points to a hidden file stream, Sir, so I refused it.")
    if not path.exists():
        raise ActionRefused(f"I could not find {visible(text)}, Sir.")
    if path.is_dir():
        return Target("folder", str(path), path.name or str(path), str(path).casefold())
    suffix = PureWindowsPath(path.name.rstrip(" .")).suffix.lower()
    warnings = name_warnings(path.name)
    sensitive = suffix in RUNS_CODE or suffix in MACRO or bool(warnings)
    if suffix in RUNS_CODE:
        warnings.append("This kind of file can run code on this PC.")
    elif suffix in MACRO:
        warnings.append("This document can contain macros that run code.")
    # Permission is remembered per file, never for a whole folder of files.
    return Target("file", str(path), visible(path.name), str(path).casefold(), sensitive, tuple(warnings))


def check_website(text: str) -> Target:
    text = text.strip()
    if CONTROL.search(text) or HIDDEN.search(text) or " " in text or "\\" in text:
        raise ActionRefused("That web address contains hidden or unusual characters, Sir, so I refused it.")
    local = re.match(r"^(?:http://)?(?:localhost|127\.0\.0\.1)(?::\d+)?(?:/|$)", text, re.I)
    if "://" not in text:
        text = ("http://" if local else "https://") + text
    parts = urlsplit(text)
    if parts.scheme.lower() not in ("http", "https"):
        raise ActionRefused("I only open normal http and https addresses, Sir.")
    if parts.username or parts.password or "@" in parts.netloc:
        raise ActionRefused("That address hides a user name before the real site, Sir, so I refused it.")
    host = (parts.hostname or "").rstrip(".")
    if not host:
        raise ActionRefused("That is not a complete web address, Sir.")
    try:
        port = parts.port
    except ValueError as exc:
        raise ActionRefused("That web address has an invalid port, Sir.") from exc
    warnings, sensitive = [], False
    try:
        ascii_host = host.encode("idna").decode("ascii") if not host.isascii() else host.lower()
    except UnicodeError as exc:
        raise ActionRefused("That web address has an invalid name, Sir.") from exc
    if "xn--" in ascii_host:
        warnings.append(f"The site name uses special letters. Its real name is {ascii_host}.")
        sensitive = True
    try:
        address = ipaddress.ip_address(ascii_host)
        if not address.is_loopback:
            warnings.append("This address is a bare number instead of a site name.")
            sensitive = True
    except ValueError:
        pass
    if parts.scheme.lower() == "http" and not local:
        warnings.append("This address is not encrypted.")
        sensitive = True
    place = ascii_host + (f":{port}" if port else "")
    path = quote(parts.path or "/", safe="/%:@!$&'()*+,;=~-._")
    clean = urlunsplit((parts.scheme.lower(), place, path, quote(parts.query, safe="=&%+/:@!$'()*,;?~-._"), parts.fragment))
    return Target("website", clean, place, "site:" + place, sensitive, tuple(warnings))


def search_target(action: WebSearch) -> Target:
    if action.site not in SITES:
        raise ActionRefused("I do not know that site, Sir.")
    name, home, template = SITES[action.site]
    address = template.format(q=quote(action.query, safe=""))
    return Target("website", address, f"{name}: {action.query}", "site:" + (urlsplit(home).hostname or ""))
