"""What is on the screen while Voice Mode waits: one small, still bar and a tray icon. Nothing here moves by itself."""

import logging
import sys
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter, QByteArray, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QCloseEvent, QGuiApplication, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from ultron.interface import theme
from ultron.interface.widgets import Dot, column, frame_panel, icon_button, label, row, set_icon

log = logging.getLogger(__name__)
MARGIN = 18


class IdleBar(QWidget):
    """Says whether the microphone is on, and has the switches to mute it, to stop Voice Mode and to open ULTRON."""

    mute = Signal()
    stop = Signal()
    open_window = Signal()

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # it never takes the keyboard from another program
        self.setWindowTitle("ULTRON Voice Mode")
        self.dot = Dot(10)
        self.title, self.note = label("", "label", wrap=False), label("", "small", wrap=False)
        self.mute_button = icon_button("mic", "Mute the microphone", self.mute.emit, "fold")
        self.stop_button = icon_button("stop", "Turn Voice Mode off", self.stop.emit, "fold")
        self.open_button = icon_button("expand", "Open ULTRON", self.open_window.emit, "fold")
        self.setLayout(
            row(self.dot, column(self.title, self.note, spacing=0), self.mute_button, self.stop_button, self.open_button, spacing=8)
        )
        self.layout().setContentsMargins(16, 8, 10, 8)  # type: ignore[union-attr]
        self.dragging: QPoint | None = None
        self.moved = False

    def show_state(self, state: str, words: str, microphone: bool) -> None:
        muted = state == "muted"
        self.dot.set(theme.current.bright if microphone else theme.current.quiet)
        self.title.setText("Microphone on" if microphone else "Microphone off")
        self.note.setText(
            {
                "idle": "Say “Hey, ULTRON”" if microphone else "I cannot hear yet",
                "starting": "Starting",
                "muted": "Muted",
                "paused": "Paused while the PC is locked",
            }.get(state, "")
        )
        set_icon(self.mute_button, "mic-off" if muted else "mic")
        tip = "Unmute the microphone" if muted else "Mute the microphone"
        self.mute_button.setToolTip(tip)
        self.mute_button.setAccessibleName(tip)
        self.setToolTip(words)
        self.setAccessibleName(f"ULTRON Voice Mode. {words}")
        self.adjustSize()
        if not self.moved:
            self.place()

    def place(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.move(area.right() - self.width() - MARGIN, area.bottom() - self.height() - MARGIN)

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        frame_panel(p, QRectF(self.rect()), alpha=1.0)
        p.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.dragging = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.dragging is not None:
            self.move(event.globalPosition().toPoint() - self.dragging)
            self.moved = True

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self.dragging = None

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.open_window.emit()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Alt+F4 on the bar turns Voice Mode off. It never leaves a microphone on without a sign."""
        event.ignore()
        self.stop.emit()


class Tray:
    """An icon beside the clock while Voice Mode is on."""

    def __init__(self, parent: QWidget, open_window: Callable[[], None], mute: Callable[[], None], stop: Callable[[], None]) -> None:
        self.icon = QSystemTrayIcon(QApplication.windowIcon(), parent)
        self.menu = QMenu(parent)
        self.menu.addAction("Open ULTRON").triggered.connect(lambda _on=False: open_window())
        self.mute_action = self.menu.addAction("Mute the microphone")
        self.mute_action.triggered.connect(lambda _on=False: mute())
        self.menu.addAction("Turn Voice Mode off").triggered.connect(lambda _on=False: stop())
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(lambda why: open_window() if why == QSystemTrayIcon.ActivationReason.DoubleClick else None)

    def show_state(self, state: str, microphone: bool) -> None:
        if state == "off":
            self.icon.hide()
            return
        self.icon.setIcon(
            theme.icon("mic" if microphone else "mic-off", theme.current.accent_text if microphone else theme.current.quiet, 24)
        )
        self.icon.setToolTip(f"ULTRON Voice Mode. Microphone {'on' if microphone else 'off'}")
        self.mute_action.setText("Unmute the microphone" if state == "muted" else "Mute the microphone")
        if QSystemTrayIcon.isSystemTrayAvailable() and not self.icon.isVisible():
            self.icon.show()


POWER, SESSION = 0x0218, 0x02B1
SUSPEND, RESUMED = {0x0004}, {0x0007, 0x0012}
LOCKED, UNLOCKED = 0x7, 0x8


class SystemWatch(QAbstractNativeEventFilter):
    """Hears from Windows when the PC goes to sleep, wakes up, is locked or unlocked. It reads nothing else."""

    def __init__(self, change: Callable[[str, bool], None]) -> None:
        super().__init__()
        self.change = change
        self.window = 0

    def attach(self, window: int) -> bool:
        """Asks Windows to report locking of the session to this window. Sleep is reported to every window."""
        if sys.platform != "win32" or window == self.window:
            return False
        import ctypes

        self.window = window
        try:
            return bool(ctypes.windll.wtsapi32.WTSRegisterSessionNotification(ctypes.c_void_p(window), 0))
        except AttributeError, OSError:
            log.warning("Windows does not report a locked session here")
            return False

    def handle(self, message: int, value: int) -> None:
        if message == POWER and value in SUSPEND:
            self.change("sleep", True)
        elif message == POWER and value in RESUMED:
            self.change("sleep", False)
        elif message == SESSION and value in (LOCKED, UNLOCKED):
            self.change("locked", value == LOCKED)

    def nativeEventFilter(self, kind: QByteArray | bytes | bytearray | memoryview, message: int) -> Any:
        name = kind.data() if isinstance(kind, QByteArray) else kind
        if sys.platform == "win32" and bytes(name) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            from ctypes import wintypes

            found = wintypes.MSG.from_address(int(message))
            if found.message in (POWER, SESSION):
                self.handle(found.message, int(found.wParam))
        return False, 0
