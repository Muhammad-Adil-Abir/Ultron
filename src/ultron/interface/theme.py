"""Colours, fonts, icons and the style sheet. Everything that gives ULTRON its look comes from the current theme.

A theme is a small JSON file with colours, font names and a few choices. It holds no code and no file names. Two come with
ULTRON: Neural Interface, the default, and Crimson Reactor. More can be put in the folder data/themes; each one is checked
first, and a theme with unreadable colours is refused.
"""

import json
import logging
import re
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, model_validator
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QFont, QFontDatabase, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

log = logging.getLogger(__name__)
DEFAULT = "neural"
BUILT_IN = ("neural", "crimson")
LARGEST_FILE = 32_000
Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9A-Fa-f]{6}$")]
FontName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9 \-]{1,40}$")]
Fonts = Annotated[list[FontName], Field(min_length=1, max_length=4)]


def luminance(colour: str) -> float:
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(one: str, two: str) -> float:
    high, low = sorted((luminance(one), luminance(two)), reverse=True)
    return (high + 0.05) / (low + 0.05)


class Theme(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: Annotated[str, StringConstraints(min_length=1, max_length=40, strip_whitespace=True)]
    back: Colour  # behind everything
    panel: Colour
    raised: Colour  # fields, cards and buttons that stand out
    text: Colour
    quiet: Colour  # less important text
    accent: Colour  # filled buttons and the microphone bar
    bright: Colour  # lines and drawings, never text
    accent_text: Colour
    warning: Colour
    good: Colour
    line: Colour
    edge: Colour
    on_accent: Colour
    frame: Colour  # border of panels
    corner: Colour  # the two lit corners of a panel
    glow: Colour  # light behind the core
    core: Literal["particles", "aperture"]
    core_colours: Annotated[list[Colour], Field(min_length=5, max_length=5)]  # from the darkest to the hottest
    corners: bool
    grid: bool
    capitals: bool
    radius: int = Field(ge=0, le=20)
    heading_fonts: Fonts
    text_fonts: Fonts
    mono_fonts: Fonts

    def text_pairs(self) -> list[tuple[str, str, str]]:
        """Every text and background pair used by the interface."""
        words = ("text", "quiet", "accent_text", "warning", "good")
        pairs = [
            (f"{word} on {behind}", getattr(self, word), getattr(self, behind)) for word in words for behind in ("back", "panel", "raised")
        ]
        return [
            *pairs,
            ("on_accent on accent", self.on_accent, self.accent),
            ("back on warning", self.back, self.warning),
            ("back on text", self.back, self.text),
        ]

    @model_validator(mode="after")
    def _readable(self) -> Theme:
        weak = [f"{name} is {ratio:.1f}" for name, one, two in self.text_pairs() if (ratio := contrast(one, two)) < 4.5]
        if weak:
            raise ValueError(f"text must have a contrast of at least 4.5: {', '.join(weak)}")
        return self


def _built_in(key: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(resources.files("ultron").joinpath(f"assets/themes/{key}.json").read_text(encoding="utf-8"))
    return data


def find(folder: Path | None = None) -> tuple[dict[str, Theme], list[str]]:
    """All themes by key, and the names of files that were refused."""
    found = {key: Theme.model_validate(_built_in(key)) for key in BUILT_IN}
    refused = []
    for file in sorted(folder.glob("*.json"))[:40] if folder is not None and folder.is_dir() else []:
        key = file.stem.lower()
        try:
            if not re.fullmatch(r"[a-z0-9_-]{1,40}", key) or key in BUILT_IN or file.stat().st_size > LARGEST_FILE:
                raise ValueError("name taken or not allowed, or file too large")
            data = json.loads(file.read_text(encoding="utf-8"))
            base = data.pop("based_on", DEFAULT) if isinstance(data, dict) else ""
            if base not in BUILT_IN:
                raise ValueError("based_on must be neural or crimson")
            found[key] = Theme.model_validate({**_built_in(base), "name": file.stem, **data})
        except (ValueError, ValidationError, OSError) as exc:
            log.info("theme %s refused: %s", file.name, str(exc).partition("[type=")[0][:300])
            refused.append(file.name)
    return found, refused


current: Theme = Theme.model_validate(_built_in(DEFAULT))


def use(theme: Theme) -> None:
    global current
    current = theme


def _families(names: list[str], *rest: str) -> list[str]:
    return [*names, "Noto Sans Bengali", *rest]


def text_families() -> list[str]:
    return _families(current.text_fonts, "Segoe UI", "Noto Sans", "sans-serif")


def heading_families() -> list[str]:
    return _families(current.heading_fonts, "Segoe UI", "sans-serif")


def mono_families() -> list[str]:
    return _families(current.mono_fonts, "Consolas", "DejaVu Sans Mono", "monospace")


def load_fonts() -> list[str]:
    names: list[str] = []
    for item in resources.files("ultron").joinpath("assets/fonts").iterdir():
        if item.name.endswith(".ttf"):
            number = QFontDatabase.addApplicationFontFromData(QByteArray(item.read_bytes()))
            names += QFontDatabase.applicationFontFamilies(number) if number >= 0 else []
    return names


def heading(size: int, weight: QFont.Weight = QFont.Weight.DemiBold) -> QFont:
    font = QFont()
    font.setFamilies(heading_families())
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def capitals(text: str) -> str:
    """Headings follow the theme: capitals or as written."""
    return text.upper() if current.capitals else text


ICONS = {
    "menu": '<rect x="2.5" y="2.5" width="13" height="13" rx="3"/><path d="M6 6.7h6M6 9h6M6 11.3h3.5"/>',
    "send": '<path d="M15.5 2.5L2.5 7.6l5.2 2.7 2.7 5.2zM15.5 2.5l-7.8 7.8"/>',
    "picture": '<rect x="2.5" y="3" width="13" height="12" rx="2"/><path d="M3 12.5l3.6-3.6 3 3 1.9-1.9 3.4 3.4"/><circle cx="11.7" cy="6.6" r="1.1"/>',
    "waves": '<path d="M3 7.5v3M6 5v8M9 2.5v13M12 5v8M15 7.5v3"/>',
    "eye": '<path d="M1.8 9S4.6 4.2 9 4.2 16.2 9 16.2 9 13.4 13.8 9 13.8 1.8 9 1.8 9z"/><circle cx="9" cy="9" r="2.1"/>',
    "pilot": '<path d="M9 2v14M2 9h14M7 4l2-2 2 2M7 14l2 2 2-2M4 7L2 9l2 2M14 7l2 2-2 2"/>',
    "down": '<path d="M4 7l5 5 5-5"/>',
    "right": '<path d="M7 4l5 5-5 5"/>',
    "up": '<path d="M4 11l5-5 5 5"/>',
    "mic-off": '<path d="M6.8 7V4.2a2.2 2.2 0 014.4 0v3.6M4 8.5a5 5 0 008.2 3.8M14 8.5c0 .6-.1 1.2-.3 1.7M9 13.5V16M3 3l12 12"/>',
    "stop": '<rect x="4.5" y="4.5" width="9" height="9" rx="1.5"/>',
    "compact": '<rect x="2.5" y="3" width="13" height="12" rx="2"/><path d="M9.5 8.5h6V15h-6z"/>',
    "expand": '<path d="M3 8V3h5M15 10v5h-5"/>',
    "minimise": '<path d="M3 9h12"/>',
    "close": '<path d="M4 4l10 10M14 4L4 14"/>',
    "attach": '<path d="M13 8.5l-4.6 4.6a2.7 2.7 0 01-3.8-3.8l5.4-5.4a1.8 1.8 0 012.6 2.6l-5.2 5.2a.9.9 0 01-1.3-1.3l4.6-4.6"/>',
    "share": '<path d="M2.5 6V3.5H5M13 3.5h2.5V6M15.5 12v2.5H13M5 14.5H2.5V12"/><rect x="6" y="7" width="6" height="4"/>',
    "mic": '<rect x="6.8" y="2" width="4.4" height="8" rx="2.2"/><path d="M4 8.5a5 5 0 0010 0M9 13.5V16"/>',
    "books": '<path d="M3 3.5h3.5v11H3zM6.5 3.5H10v11H6.5zM11 4.2l3.2-.8 1.9 10.4-3.2.8z"/>',
    "history": '<circle cx="9" cy="9" r="6"/><path d="M9 5.5V9l2.5 1.5"/>',
    "memory": '<path d="M5 3h8v12l-4-3-4 3z"/>',
    "settings": '<circle cx="9" cy="9" r="2.2"/><path d="M7.4 3.7L7.8 2.0L10.2 2.0L10.6 3.7L11.6 4.2L13.1 3.2L14.8 4.9L13.8 6.4L14.3 7.4L16.0 7.8L16.0 10.2L14.3 10.6L13.8 11.6L14.8 13.1L13.1 14.8L11.6 13.8L10.6 14.3L10.2 16.0L7.8 16.0L7.4 14.3L6.4 13.8L4.9 14.8L3.2 13.1L4.2 11.6L3.7 10.6L2.0 10.2L2.0 7.8L3.7 7.4L4.2 6.4L3.2 4.9L4.9 3.2L6.4 4.2z"/>',
    "plus": '<path d="M9 3.5v11M3.5 9h11"/>',
}


@lru_cache(maxsize=160)
def icon(name: str, colour: str, size: int = 20) -> QIcon:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 18" fill="none" stroke="{colour}" stroke-width="1.5" '
        f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    result = QIcon()
    for scale in (1, 2, 3):
        image = QImage(size * scale, size * scale, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, size * scale, size * scale))
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(scale)
        result.addPixmap(pixmap)
    return result


def style_sheet(scale: int = 100) -> str:
    def px(size: float) -> int:
        return round(size * scale / 100)

    t = current
    assets = Path(str(resources.files("ultron").joinpath("assets"))).as_posix()
    arrow = "" if luminance(t.back) < 0.3 else "-dark"  # small pictures for light and dark themes
    check = "" if luminance(t.on_accent) > 0.3 else "-dark"
    families, heads, mono = (", ".join(f'"{f}"' for f in names) for names in (text_families(), heading_families(), mono_families()))
    spacing = f"letter-spacing: {1.2 * scale / 100:.1f}px;" if t.capitals else ""
    title, section, brand = (22, 15, 22) if t.capitals else (30, 20, 26)  # a typewriter face looks larger than a narrow one
    pill = px(38) // 2 if t.capitals else t.radius
    return f"""
    * {{ font-family: {families}; font-size: {px(15)}px; color: {t.text}; }}
    QWidget#root, QDialog {{ background: {t.back}; }}
    QWidget#root {{ border: 1px solid {t.line}; }}
    QWidget#sheet {{ background: {t.panel}; }}
    QLabel {{ background: transparent; }}
    QLabel#brand {{ font-family: {heads}; font-size: {px(brand)}px; font-weight: 700; color: {t.accent_text if t.capitals else t.text}; padding-left: 4px; }}
    QLabel#promise {{ color: {t.quiet}; font-size: {px(13)}px; padding-left: 4px; }}
    QLabel#clock {{ font-family: {mono}; font-size: {px(23)}px; }}
    QLabel#date {{ font-family: {mono}; font-size: {px(13)}px; color: {t.quiet}; }}
    QLabel#state {{ font-family: {heads}; font-size: {px(17 if t.capitals else 30)}px; font-weight: 600; color: {t.accent_text if t.capitals else t.text};
        letter-spacing: {3 * scale / 100 if t.capitals else 0:.1f}px; }}
    QLabel#title {{ font-family: {heads}; font-size: {px(title)}px; font-weight: 600; }}
    QLabel#section {{ font-family: {heads}; font-size: {px(section)}px; font-weight: 600; {spacing} color: {t.accent_text if t.capitals else t.text}; }}
    QLabel#label {{ font-family: {mono if t.capitals else families}; font-size: {px(13)}px; }}
    QLabel#value {{ font-size: {px(13)}px; }}
    QLabel#you {{ font-family: {mono if t.capitals else families}; font-size: {px(12.5)}px; color: {t.quiet}; }}
    QLabel#me {{ font-family: {mono if t.capitals else families}; font-size: {px(12.5)}px; color: {t.accent_text}; }}
    QLabel#quiet {{ color: {t.quiet}; }}
    QLabel#small {{ color: {t.quiet}; font-size: {px(13)}px; }}
    QLabel#ember {{ color: {t.accent_text}; font-size: {px(13)}px; }}
    QLabel#good {{ color: {t.good}; font-size: {px(13)}px; }}
    QLabel#warn {{ color: {t.warning}; }}
    QLabel#strong {{ font-weight: 600; }}
    QPushButton {{ min-height: {px(44)}px; padding: 0 {px(18)}px; border: 1px solid {t.edge}; border-radius: {t.radius}px; background: transparent; font-weight: 500; }}
    QPushButton:hover {{ background: {t.raised}; }}
    QPushButton:pressed {{ background: {t.line}; }}
    QPushButton:focus {{ border: 2px solid {t.text}; }}
    QPushButton:disabled {{ color: {t.quiet}; border-color: {t.line}; }}
    QPushButton#primary {{ background: {t.accent}; color: {t.on_accent}; border: 2px solid {t.accent}; font-weight: 600; }}
    QPushButton#primary:hover {{ border-color: {t.bright}; }}
    QPushButton#primary:focus {{ border: 2px solid {t.text}; }}
    QPushButton#primary:disabled {{ background: {t.raised}; color: {t.quiet}; border-color: {t.raised}; }}
    QPushButton#safe {{ background: {t.text}; color: {t.back}; border: 2px solid {t.text}; font-weight: 600; }}
    QPushButton#safe:hover {{ background: {t.on_accent}; }}
    QPushButton#safe:focus {{ border: 2px solid {t.accent_text}; }}
    QPushButton#risky {{ color: {t.warning}; border-color: {t.warning}; }}
    QPushButton#small {{ min-height: {px(32)}px; padding: 0 {px(12)}px; font-size: {px(13)}px; }}
    QPushButton#tool {{ min-width: {px(44)}px; min-height: {px(44)}px; padding: 0; border: 1px solid {t.frame}; background: {t.panel}; }}
    QPushButton#tool:hover {{ background: {t.raised}; border-color: {t.corner}; }}
    QPushButton#tool:focus {{ border: 2px solid {t.text}; }}
    QPushButton#tool:checked {{ background: {t.accent}; border-color: {t.accent}; }}
    QPushButton#tool:disabled {{ border-color: {t.line}; }}
    QPushButton#fold {{ min-width: {px(30)}px; min-height: {px(30)}px; padding: 0; border: 2px solid transparent; }}
    QPushButton#fold:focus {{ border: 2px solid {t.text}; }}
    QPushButton#plain {{ min-height: {px(26)}px; padding: 0; border: 2px solid transparent; font-size: {px(13)}px; color: {t.quiet}; }}
    QPushButton#plain:hover {{ color: {t.text}; background: transparent; }}
    QPushButton#plain:focus {{ border: 2px solid {t.text}; }}
    QPushButton#mode {{ font-family: {heads}; min-height: {px(24)}px; padding: 0 2px; border: 2px solid transparent; font-size: {px(13 if t.capitals else 16)}px;
        font-weight: 500; text-align: left; }}
    QPushButton#mode:hover {{ color: {t.accent_text}; background: transparent; }}
    QPushButton#mode:focus {{ border: 2px solid {t.text}; }}
    QPushButton#toggle {{ font-family: {heads if t.capitals else families}; font-size: {px(13.5 if t.capitals else 15)}px; min-height: {px(38)}px; border-radius: {pill}px;
        border: 1px solid {t.bright if t.capitals else t.edge}; background: {t.panel}; }}
    QPushButton#toggle:hover {{ background: {t.raised}; }}
    QPushButton#toggle:focus {{ border: 2px solid {t.text}; }}
    QPushButton#toggle:checked {{ background: {t.accent}; color: {t.on_accent}; border-color: {t.accent}; font-weight: 600; }}
    QPushButton#toggle:checked:focus {{ border: 2px solid {t.text}; }}
    QPushButton#segment {{ border: 2px solid transparent; border-radius: 6px; }}
    QPushButton#segment:checked {{ background: {t.accent}; color: {t.on_accent}; font-weight: 600; }}
    QPushButton#segment:focus {{ border: 2px solid {t.text}; }}
    QFrame#segments, QFrame#card {{ background: {t.raised}; border-radius: {t.radius}px; }}
    QFrame#notice {{ background: {t.warning}; }}
    QFrame#notice QLabel {{ color: {t.back}; font-weight: 600; }}
    QFrame#notice QPushButton {{ color: {t.back}; border-color: {t.back}; }}
    QFrame#mic {{ background: {t.accent}; }}
    QFrame#mic QLabel {{ color: {t.on_accent}; font-weight: 600; }}
    QFrame#mic QPushButton {{ background: {t.text}; color: {t.back}; border: 2px solid {t.text}; }}
    QFrame#mic QPushButton:focus {{ border: 2px solid {t.back}; }}
    QFrame#ask {{ background: {t.raised}; border: 1px solid {t.warning}; border-radius: 12px; }}
    QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ min-height: {px(40)}px; background: {t.back}; border: 1px solid {t.edge}; border-radius: {t.radius}px;
        padding: 0 {px(12)}px; selection-background-color: {t.accent}; selection-color: {t.on_accent}; }}
    QPlainTextEdit {{ padding: {px(8)}px {px(12)}px; }}
    QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 2px solid {t.text}; }}
    QLineEdit#command {{ min-height: {px(42)}px; font-size: {px(16)}px; background: transparent; border: 0; border-radius: 0; }}
    QLineEdit#command:focus {{ border: 0; }}
    QComboBox::drop-down {{ border: 0; width: {px(32)}px; }}
    QComboBox::down-arrow {{ image: url("{assets}/arrow-down{arrow}.svg"); width: {px(16)}px; height: {px(16)}px; }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-position: top right; width: {px(28)}px; border: 0; }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-position: bottom right; width: {px(28)}px; border: 0; }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{assets}/arrow-up{arrow}.svg"); width: {px(13)}px; height: {px(13)}px; }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{assets}/arrow-down{arrow}.svg"); width: {px(13)}px; height: {px(13)}px; }}
    QComboBox QAbstractItemView {{ background: {t.raised}; border: 1px solid {t.edge}; selection-background-color: {t.accent}; selection-color: {t.on_accent}; }}
    QCheckBox, QRadioButton {{ spacing: {px(10)}px; min-height: {px(32)}px; }}
    QCheckBox::indicator {{ width: {px(20)}px; height: {px(20)}px; border: 1px solid {t.edge}; border-radius: 5px; background: {t.back}; }}
    QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.bright}; image: url("{assets}/check{check}.svg"); }}
    QCheckBox::indicator:focus {{ border-color: {t.text}; }}
    QCheckBox:focus {{ text-decoration: underline; }}
    QSlider::groove:horizontal {{ height: {px(6)}px; background: {t.raised}; border-radius: {px(3)}px; }}
    QSlider::handle:horizontal {{ width: {px(20)}px; margin: -{px(7)}px 0; border-radius: {px(10)}px; background: {t.bright}; border: 2px solid {t.back}; }}
    QSlider::handle:horizontal:focus {{ border: 2px solid {t.text}; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t.edge}; border-radius: 3px; min-height: 36px; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; height: 0; }}
    QTextBrowser {{ background: transparent; border: 0; selection-background-color: {t.accent}; selection-color: {t.on_accent}; }}
    QListWidget, QTableWidget {{ background: {t.panel}; border: 1px solid {t.line}; border-radius: {t.radius}px; outline: 0; gridline-color: {t.line}; }}
    QListWidget::item {{ padding: {px(10)}px; border-bottom: 1px solid {t.line}; }}
    QListWidget::item:selected, QTableWidget::item:selected {{ background: {t.accent}; color: {t.on_accent}; }}
    QHeaderView::section {{ background: {t.raised}; border: 0; padding: {px(8)}px; font-weight: 600; }}
    QTabBar::tab {{ padding: {px(12)}px {px(16)}px; color: {t.quiet}; border-bottom: 3px solid transparent; }}
    QTabBar::tab:selected {{ color: {t.text}; border-bottom: 3px solid {t.bright}; }}
    QTabBar::tab:focus {{ color: {t.text}; border-bottom: 3px solid {t.text}; }}
    QTabWidget::pane {{ border: 0; border-top: 1px solid {t.line}; }}
    QProgressBar {{ background: {t.raised}; border: 0; border-radius: 4px; min-height: 8px; max-height: 8px; }}
    QProgressBar::chunk {{ background: {t.bright}; border-radius: 4px; }}
    QToolTip {{ background: {t.raised}; color: {t.text}; border: 1px solid {t.edge}; padding: 6px; }}
    QMenu {{ background: {t.panel}; border: 1px solid {t.frame}; padding: 6px; }}
    QMenu::item {{ padding: {px(9)}px {px(22)}px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {t.accent}; color: {t.on_accent}; }}
    QMenu::item:disabled {{ color: {t.quiet}; }}
    QMenu::separator {{ height: 1px; background: {t.line}; margin: 6px 8px; }}
    """


def apply(app: QApplication, scale: int) -> None:
    font = QFont()
    font.setFamilies(text_families())
    font.setPixelSize(round(15 * scale / 100))
    app.setFont(font)
    app.setStyleSheet(style_sheet(scale))
