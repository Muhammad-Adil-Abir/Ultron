"""Building blocks: message cards, transcript, status panel, buttons and safe rich text."""

import re
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ultron.interface import theme


def label(text: str = "", name: str = "", *, wrap: bool = True, selectable: bool = False) -> QLabel:
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)  # text from files, models or the web is never treated as markup
    item.setWordWrap(wrap)
    if name:
        item.setObjectName(name)
    if selectable:
        item.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    return item


def breakable(text: str) -> str:
    """Lets long paths and addresses wrap at their separators, or anywhere when they have none."""
    text = re.sub(r"([\\/&?=_.\-])(?=\S)", "\\1\u200b", text)
    return re.sub(r"([^\s\u200b]{24})(?=[^\s\u200b])", "\\1\u200b", text)


def button(text: str, action: Callable[[], Any] | None = None, name: str = "", *, tip: str = "") -> QPushButton:
    item = QPushButton(text)
    if name:
        item.setObjectName(name)
    if tip:
        item.setToolTip(tip)
        item.setAccessibleName(tip)
    if action:
        item.clicked.connect(lambda _checked=False: action())
    item.setAutoDefault(False)
    return item


def icon_button(icon: str, tip: str, action: Callable[[], Any] | None, name: str = "tool") -> QPushButton:
    item = button("", action, name, tip=tip)
    item.setIconSize(QSize(20, 20))
    set_icon(item, icon)
    return item


def set_icon(item: QPushButton, icon: str) -> None:
    """The name is kept on the button, so that `retint` can draw it again in the colours of a new theme."""
    item.setProperty("icon_name", icon)
    chosen = item.isCheckable() and item.isChecked()
    item.setIcon(theme.icon(icon, theme.current.on_accent if chosen else theme.current.text, item.iconSize().width()))


def retint(root: QWidget, scale: int = 0) -> None:
    """Draws the pictures on all buttons again. With `scale`, in per cent, they also follow the text size."""
    for item in root.findChildren(QPushButton):
        if name := item.property("icon_name"):
            if scale:
                plain = item.property("icon_size") or item.iconSize().width()
                item.setProperty("icon_size", plain)
                item.setIconSize(QSize(round(plain * scale / 100), round(plain * scale / 100)))
            set_icon(item, name)


def row(*items: QWidget | QLayout | int, spacing: int = 8) -> QHBoxLayout:
    box = QHBoxLayout()
    box.setSpacing(spacing)
    box.setContentsMargins(0, 0, 0, 0)
    for item in items:
        if isinstance(item, int):
            box.addStretch(item)
        elif isinstance(item, QLayout):
            box.addLayout(item)
        else:
            box.addWidget(item)
    return box


def column(*items: QWidget | QLayout | int, spacing: int = 8, margins: tuple[int, int, int, int] = (0, 0, 0, 0)) -> QVBoxLayout:
    box = QVBoxLayout()
    box.setSpacing(spacing)
    box.setContentsMargins(*margins)
    for item in items:
        if isinstance(item, int):
            box.addStretch(item)
        elif isinstance(item, QLayout):
            box.addLayout(item)
        else:
            box.addWidget(item)
    return box


def clear(layout: QLayout) -> None:
    while (item := layout.takeAt(0)) is not None:
        if (widget := item.widget()) is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif (inner := item.layout()) is not None:
            clear(inner)


class RichText(QTextBrowser):
    """Shows formatted replies. It never loads pictures or files, and links only raise a signal."""

    link = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setOpenLinks(False)
        self.setOpenExternalLinks(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setTabChangesFocus(True)
        self.document().setDocumentMargin(0)
        self.document().setIndentWidth(26)  # room for the number of a list with more than nine points
        self.anchorClicked.connect(lambda url: self.link.emit(url.toString()))
        self.document().documentLayout().documentSizeChanged.connect(lambda _size: self._fit())

    def loadResource(self, kind: int, name: QUrl | str) -> Any:
        return None

    def show_plain(self, text: str) -> None:
        self.setPlainText(text)

    def add_plain(self, text: str) -> None:
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)

    def show_markdown(self, text: str) -> None:
        text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)  # no remote pictures
        text = re.sub(r"<(?=[a-zA-Z/!])", "&lt;", text) if "```" not in text else text
        self.setMarkdown(text)
        self._style()

    def _style(self) -> None:
        block = self.document().begin()
        after_code = False
        whole = QTextCursor(self.document())
        whole.beginEditBlock()  # one layout pass at the end, instead of one for every line
        while block.isValid():
            form = block.blockFormat()
            cursor = QTextCursor(block)
            if form.hasProperty(QTextFormat.Property.BlockCodeFence) or form.hasProperty(QTextFormat.Property.BlockCodeLanguage):
                shape = QTextBlockFormat(form)
                shape.setBackground(QColor(theme.current.back))
                shape.setLeftMargin(0)
                shape.setNonBreakableLines(False)
                after_code = True
                cursor.setBlockFormat(shape)
                cursor.select(QTextCursor.SelectionType.BlockUnderCursor)
                letters = QTextCharFormat()
                letters.setFontFamilies(theme.mono_families())
                cursor.mergeCharFormat(letters)
            else:
                shape = QTextBlockFormat(form)
                shape.setBottomMargin(6)
                shape.setTopMargin(10 if after_code else shape.topMargin())
                after_code = False
                cursor.setBlockFormat(shape)
            for piece in block.textFormats():
                if piece.format.isAnchor():
                    part = QTextCursor(self.document())
                    part.setPosition(block.position() + piece.start)
                    part.setPosition(block.position() + piece.start + piece.length, QTextCursor.MoveMode.KeepAnchor)
                    colour = QTextCharFormat()
                    colour.setForeground(QColor(theme.current.accent_text))
                    part.mergeCharFormat(colour)
            block = block.next()
        whole.endEditBlock()

    def _fit(self) -> None:
        height = int(self.document().size().height()) + 4
        if height != self.height():
            self.setFixedHeight(max(24, height))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()


class MessageCard(QWidget):
    """One message: who, when, text, how it was answered, and buttons that fit it."""

    link = Signal(str)

    def __init__(self, role: str, who: str, text: str, *, plain: bool = False) -> None:
        super().__init__()
        self.role, self.text = role, text
        self.who = label("", "me" if role == "assistant" else "you")
        self.body = RichText()
        self.body.setAccessibleName(f"Message from {who}")
        self.body.link.connect(self.link)
        self.extra = QVBoxLayout()
        self.extra.setSpacing(8)
        self.setLayout(column(self.who, self.body, self.extra, spacing=3))
        self.set_who(who)
        self.set_text(text, plain=plain or role == "user")

    def set_text(self, text: str, *, plain: bool = False) -> None:
        self.text = text
        if plain:
            self.body.show_plain(text)
        else:
            self.body.show_markdown(text)

    def append_text(self, text: str) -> None:
        self.text += text
        self.body.add_plain(text)

    def set_who(self, who: str) -> None:
        """ULTRON or the user first, in the capitals of the theme, then how and when."""
        self.whole_name = who
        name, comma, rest = who.partition(",")
        self.who.setText(theme.capitals(name) + comma + rest)

    def add(self, item: QWidget | QLayout) -> None:
        if isinstance(item, QLayout):
            self.extra.addLayout(item)
        else:
            self.extra.addWidget(item)

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.text)


class Transcript(QScrollArea):
    MOST = 150  # messages on screen; each one costs memory, and older ones stay in Conversations

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName("Conversation")
        inner = QWidget()
        self.stack = QVBoxLayout(inner)
        self.stack.setContentsMargins(0, 0, 10, 0)
        self.stack.setSpacing(18)
        self.earlier = label("Earlier messages are in Conversations.", "small")
        self.earlier.hide()
        self.stack.addWidget(self.earlier)
        self.stack.addStretch(1)
        self.setWidget(inner)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)  # as high as its messages, and no higher
        inner.installEventFilter(self)
        self._stick = True
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(lambda _low, high: bar.setValue(high) if self._stick else None)
        bar.valueChanged.connect(self._moved)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Resize):
            self.updateGeometry()
        return super().eventFilter(watched, event)

    def sizeHint(self) -> QSize:
        inner = self.widget()
        return QSize(260, inner.sizeHint().height() + 2 if inner is not None else 60)

    def minimumSizeHint(self) -> QSize:
        return QSize(180, 60)

    def _moved(self, value: int) -> None:
        self._stick = value >= self.verticalScrollBar().maximum() - 30

    def cards(self) -> list[MessageCard]:
        items = [item.widget() for i in range(self.stack.count()) if (item := self.stack.itemAt(i)) is not None]
        return [w for w in items if isinstance(w, MessageCard)]

    def add(self, widget: QWidget) -> None:
        self._stick = True
        self.stack.insertWidget(self.stack.count() - 1, widget)
        cards = self.cards()
        for old in cards[: max(0, len(cards) - self.MOST)]:
            self._drop(old)
            self.earlier.show()

    def _drop(self, card: MessageCard) -> None:
        self.stack.removeWidget(card)
        card.setParent(None)
        card.deleteLater()

    def clear(self) -> None:
        self.earlier.hide()
        for card in self.cards():
            self._drop(card)


class Segments(QFrame):
    """One choice out of a few, such as the AI mode."""

    chosen = Signal(str)

    def __init__(self, options: list[tuple[str, str]], name: str) -> None:
        super().__init__()
        self.setObjectName("segments")
        self.setAccessibleName(name)
        self.group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        box = QHBoxLayout(self)
        box.setContentsMargins(4, 4, 4, 4)
        box.setSpacing(4)
        for key, text in options:
            item = button(text, None, "segment")
            item.setCheckable(True)
            item.setAccessibleName(f"{name}: {text}")
            item.clicked.connect(lambda _c=False, k=key: self.chosen.emit(k))
            self.group.addButton(item)
            self.buttons[key] = item
            box.addWidget(item, 1)

    def select(self, key: str) -> None:
        self.buttons[key].setChecked(True)


class Panel(QFrame):
    """A framed part of the window with a title that can be folded away."""

    folded = Signal(bool)

    def __init__(self, title: str, body: QWidget, *, beside: QWidget | None = None, fold_tip: str = "") -> None:
        super().__init__()
        self.name, self.body, self.open = title, body, True
        self.title = label("", "section", wrap=False)
        self.fold = icon_button("down", "", None, "fold")
        self.fold.setIconSize(QSize(16, 16))
        self.fold.clicked.connect(lambda: self.set_open(not self.open))
        self.fold_tip = fold_tip or title.lower()
        top = row(self.title, *([beside, 1] if beside is not None else [1]), self.fold, spacing=10)
        self.setLayout(column(top, body, spacing=8, margins=(16, 10, 12, 14)))
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.retitle()
        self.set_open(True)

    def retitle(self) -> None:
        self.title.setText(theme.capitals(self.name))
        self.update()

    def set_open(self, on: bool) -> None:
        changed, self.open = self.open != on, on
        self.body.setVisible(on)
        set_icon(self.fold, "down" if on else "right")
        tip = f"{'Hide' if on else 'Show'} the {self.fold_tip}"
        self.fold.setToolTip(tip)
        self.fold.setAccessibleName(tip)
        if changed:
            self.folded.emit(on)

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        frame_panel(p, QRectF(self.rect()))
        p.end()


def frame_panel(p: QPainter, area: QRectF, *, alpha: float = 0.84, radius: float | None = None, lit: bool = False) -> None:
    """The panel shape of the theme: a thin frame and, if the theme wants it, two lit corners. `lit` shows keyboard focus."""
    t = theme.current
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    area = area.adjusted(1, 1, -1, -1)
    size = float(t.radius if radius is None else radius)
    fill = QColor(t.panel)
    fill.setAlphaF(alpha)
    p.setBrush(fill)
    p.setPen(QPen(QColor(t.corner), 1.6) if lit else QPen(QColor(t.frame), 1))
    p.drawRoundedRect(area, size, size)
    if not t.corners:
        return
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(t.corner), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    leg, turn = 9.0, 2 * size
    first = QPainterPath(QPointF(area.left(), area.top() + size + leg))
    first.lineTo(area.left(), area.top() + size)
    first.arcTo(QRectF(area.left(), area.top(), turn, turn), 180, -90)
    first.lineTo(area.left() + size + leg, area.top())
    p.drawPath(first)
    last = QPainterPath(QPointF(area.right(), area.bottom() - size - leg))
    last.lineTo(area.right(), area.bottom() - size)
    last.arcTo(QRectF(area.right() - turn, area.bottom() - turn, turn, turn), 0, -90)
    last.lineTo(area.right() - size - leg, area.bottom())
    p.drawPath(last)


class History(QWidget):
    """The last minute and a half of CPU use as a small filled line."""

    def __init__(self) -> None:
        super().__init__()
        self.values: deque[float] = deque(maxlen=60)
        self.setFixedHeight(22)

    def add(self, value: float) -> None:
        self.values.append(max(0.0, min(100.0, value)))
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        p, t = QPainter(self), theme.current
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        back = QColor(t.accent)
        back.setAlphaF(0.20)
        p.fillRect(self.rect(), back)
        if self.values:
            wide, high, step = self.width(), self.height(), self.width() / 59
            line = QPainterPath()
            points = [QPointF(wide - (len(self.values) - 1 - i) * step, high - 1 - v / 100 * (high - 3)) for i, v in enumerate(self.values)]
            line.moveTo(points[0].x(), high)
            for point in points:
                line.lineTo(point)
            line.lineTo(wide, high)
            fill = QLinearGradient(0, 0, 0, high)
            fill.setColorAt(0, QColor(t.corner))
            fill.setColorAt(1, QColor(t.accent))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawPath(line)
        p.end()


class Gauge(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.percent = 0.0
        self.setFixedHeight(6)

    def set(self, percent: float) -> None:
        if abs(percent - self.percent) >= 0.4:
            self.percent = max(0.0, min(100.0, percent))
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        p, t = QPainter(self), theme.current
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.line))
        p.drawRoundedRect(QRectF(self.rect()), 3, 3)
        p.setBrush(QColor(t.bright))
        p.drawRoundedRect(QRectF(0, 0, max(6.0, self.width() * self.percent / 100), self.height()), 3, 3)
        p.end()


class Dot(QWidget):
    """A small round light beside a status word."""

    def __init__(self, size: int = 9) -> None:
        super().__init__()
        self.setFixedSize(size, size)
        self.colour = ""

    def set(self, colour: str) -> None:
        if colour != self.colour:
            self.colour = colour
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.colour or theme.current.bright))
        p.drawEllipse(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        p.end()


class SystemPanel(QWidget):
    """Real readings. The first rows are always shown; the others open with the arrow at the bottom."""

    ALWAYS = ("Model", "Speed", "Ears", "Voice", "Uptime")
    MORE = ("ULTRON", "Engine", "Provider", "Internet", "Cloud cost", "Vault")

    def __init__(self) -> None:
        super().__init__()
        self.names: dict[str, QLabel] = {}
        self.values: dict[str, QLabel] = {}
        for name in ("CPU", "RAM", *self.ALWAYS, *self.MORE):
            self.names[name] = label("", "label", wrap=False)
            value = label("", "value")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            value.setAccessibleName(name)
            self.values[name] = value
        self.values["CPU"].setWordWrap(False)
        self.values["RAM"].setWordWrap(False)
        self.cpu_line, self.ram_line = History(), Gauge()
        self.rule = QFrame()
        self.rule.setFixedHeight(1)
        self.extra = QWidget()
        self.extra.setLayout(self._grid(self.MORE))
        self.extra.hide()
        self.more = button("More readings", self._toggle, "plain")
        self.setLayout(
            column(
                row(self.names["CPU"], 1, self.values["CPU"]),
                self.cpu_line,
                row(self.names["RAM"], 1, self.values["RAM"]),
                self.ram_line,
                self.rule,
                self._grid(self.ALWAYS),
                self.extra,
                self.more,
                spacing=7,
            )
        )
        self.retitle()

    def _grid(self, names: tuple[str, ...]) -> QGridLayout:
        grid = QGridLayout()
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        for index, name in enumerate(names):
            grid.addWidget(self.names[name], index, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(self.values[name], index, 1)
        return grid

    def _toggle(self) -> None:
        on = not self.extra.isVisible()
        self.extra.setVisible(on)
        self.more.setText("Fewer readings" if on else "More readings")

    def retitle(self) -> None:
        for name, item in self.names.items():
            item.setText(theme.capitals(name))
        self.rule.setStyleSheet(f"background: {theme.current.frame};")
        self.update()

    def set(self, name: str, text: str) -> None:
        if self.values[name].text() != text:
            self.values[name].setText(text)
            self.values[name].setAccessibleDescription(text)


class CommandLine(QLineEdit):
    """The command bar input, with Up and Down for earlier messages."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("command")
        self.setPlaceholderText("Type a command…")
        self.setAccessibleName("Type a command")
        self.setMaxLength(20_000)
        self._sent: list[str] = []
        self._at = 0

    def remember(self, text: str) -> None:
        if text and (not self._sent or self._sent[-1] != text):
            self._sent.append(text)
        self._at = len(self._sent)

    def forget(self) -> None:
        self._sent.clear()
        self._at = 0

    def keyPressEvent(self, event: Any) -> None:
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and self._sent:
            self._at = max(0, min(len(self._sent), self._at + (-1 if event.key() == Qt.Key.Key_Up else 1)))
            self.setText(self._sent[self._at] if self._at < len(self._sent) else "")
            return
        super().keyPressEvent(event)


class Banner(QFrame):
    """A short message across the top that goes away by itself."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("notice")
        self.text = label("")
        self.close_button = button("Close", self.hide, "small", tip="Close this message")
        box = QHBoxLayout(self)
        box.setContentsMargins(24, 6, 16, 6)
        box.addWidget(self.text, 1)
        box.addWidget(self.close_button)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_text(self, text: str, seconds: int = 8) -> None:
        self.text.setText(text)
        self.setAccessibleName(text)
        self.show()
        self._timer.start(seconds * 1000)


def clock(moment: float) -> str:
    return time.strftime("%H:%M", time.localtime(moment))


def scrolling(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(widget)
    return area
