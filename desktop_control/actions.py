"""The complete list of things ULTRON can do on the desktop. Anything not listed here cannot be done."""

from enum import IntEnum, StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Level(IntEnum):
    LOOK = 0  # reads only
    ALLOWED = 1  # the user already approved this target
    NEW = 2  # asks once and can remember
    SENSITIVE = 3  # asks every time, never remembered
    REFUSED = 4  # not available


class Origin(StrEnum):
    """Who asked. There is deliberately no value for documents, web pages, images or AI replies."""

    TYPED = "typed"
    SPOKEN = "spoken"
    CLICKED = "clicked"
    PILOT = "pilot"


class _Action(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class OpenNamed(_Action):
    """'Open X' where X may be an app, a linked name, a folder or a website. Resolved before anything runs."""

    kind: Literal["open_named"] = "open_named"
    name: str = Field(min_length=1, max_length=200)


class OpenApp(_Action):
    kind: Literal["open_app"] = "open_app"
    name: str = Field(min_length=1, max_length=200)


class OpenFolder(_Action):
    kind: Literal["open_folder"] = "open_folder"
    path: str = Field(min_length=1, max_length=2000)


class OpenFile(_Action):
    kind: Literal["open_file"] = "open_file"
    path: str = Field(min_length=1, max_length=2000)


class OpenWebsite(_Action):
    kind: Literal["open_website"] = "open_website"
    address: str = Field(min_length=1, max_length=2000)


class WebSearch(_Action):
    kind: Literal["web_search"] = "web_search"
    site: str = Field("google", max_length=60)
    query: str = Field(min_length=1, max_length=400)


class FindFiles(_Action):
    kind: Literal["find_files"] = "find_files"
    query: str = Field(min_length=1, max_length=200)
    newest: bool = False


class CloseApp(_Action):
    kind: Literal["close_app"] = "close_app"
    name: str = Field(min_length=1, max_length=200)


class OpenSettings(_Action):
    kind: Literal["open_settings"] = "open_settings"
    page: str = Field("", max_length=60)


class ShowStatus(_Action):
    kind: Literal["show_status"] = "show_status"


class Unavailable(_Action):
    """A recognised request that ULTRON refuses on purpose."""

    kind: Literal["unavailable"] = "unavailable"
    what: str = Field(max_length=80)


Action = Annotated[
    OpenNamed | OpenApp | OpenFolder | OpenFile | OpenWebsite | WebSearch | FindFiles | CloseApp | OpenSettings | ShowStatus | Unavailable,
    Field(discriminator="kind"),
]
ACTIONS: TypeAdapter[Action] = TypeAdapter(Action)
PILOT_KINDS = ("open_named", "open_app", "open_folder", "open_file", "open_website", "web_search", "close_app")


def describe(action: Action) -> str:
    match action:
        case OpenNamed(name=name) | OpenApp(name=name):
            return f"Open {name}"
        case OpenFolder(path=path):
            return f"Open the folder {path}"
        case OpenFile(path=path):
            return f"Open the file {path}"
        case OpenWebsite(address=address):
            return f"Open {address}"
        case WebSearch(site=site, query=query):
            return f"Search {SITES[site][0] if site in SITES else site} for “{query}”"
        case FindFiles(query=query, newest=newest):
            return f"Find the newest file matching “{query}”" if newest else f"Find files matching “{query}”"
        case CloseApp(name=name):
            return f"Close {name}"
        case OpenSettings(page=page):
            return f"Open Windows settings{f' for {page}' if page else ''}"
        case ShowStatus():
            return "Show the system status"
        case Unavailable(what=what):
            return what
    return ""


SITES: dict[str, tuple[str, str, str]] = {
    # id: (name, home address, search address)
    "google": ("Google", "https://www.google.com/", "https://www.google.com/search?q={q}"),
    "youtube": ("YouTube", "https://www.youtube.com/", "https://www.youtube.com/results?search_query={q}"),
    "bing": ("Bing", "https://www.bing.com/", "https://www.bing.com/search?q={q}"),
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/", "https://duckduckgo.com/?q={q}"),
    "wikipedia": ("Wikipedia", "https://www.wikipedia.org/", "https://en.wikipedia.org/w/index.php?search={q}"),
    "github": ("GitHub", "https://github.com/", "https://github.com/search?q={q}"),
    "stackoverflow": ("Stack Overflow", "https://stackoverflow.com/", "https://stackoverflow.com/search?q={q}"),
    "gmail": ("Gmail", "https://mail.google.com/", "https://mail.google.com/mail/u/0/#search/{q}"),
    "facebook": ("Facebook", "https://www.facebook.com/", "https://www.facebook.com/search/top?q={q}"),
    "amazon": ("Amazon", "https://www.amazon.com/", "https://www.amazon.com/s?k={q}"),
}
SITE_NAMES = {
    "google": "google",
    "গুগল": "google",
    "youtube": "youtube",
    "you tube": "youtube",
    "ইউটিউব": "youtube",
    "bing": "bing",
    "duckduckgo": "duckduckgo",
    "duck duck go": "duckduckgo",
    "wikipedia": "wikipedia",
    "উইকিপিডিয়া": "wikipedia",
    "github": "github",
    "git hub": "github",
    "গিটহাব": "github",
    "stack overflow": "stackoverflow",
    "stackoverflow": "stackoverflow",
    "gmail": "gmail",
    "জিমেইল": "gmail",
    "facebook": "facebook",
    "ফেসবুক": "facebook",
    "amazon": "amazon",
}
SETTINGS_PAGES = {
    "": "ms-settings:",
    "bluetooth": "ms-settings:bluetooth",
    "wifi": "ms-settings:network-wifi",
    "wi-fi": "ms-settings:network-wifi",
    "network": "ms-settings:network-status",
    "sound": "ms-settings:sound",
    "display": "ms-settings:display",
    "microphone": "ms-settings:privacy-microphone",
    "privacy": "ms-settings:privacy",
    "apps": "ms-settings:appsfeatures",
    "storage": "ms-settings:storagesense",
    "update": "ms-settings:windowsupdate",
    "battery": "ms-settings:batterysaver",
    "about": "ms-settings:about",
    "notifications": "ms-settings:notifications",
    "keyboard": "ms-settings:easeofaccess-keyboard",
    "mouse": "ms-settings:mousetouchpad",
    "date": "ms-settings:dateandtime",
    "time": "ms-settings:dateandtime",
}
