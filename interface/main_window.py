"""The main window. It shows what is happening and passes the user's wishes to the application."""

import contextlib
import logging
import sys
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QColor,
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QRadialGradient,
    QResizeEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ultron.app import Application
from ultron.cloud_ai.providers import PROVIDERS
from ultron.core.config import Settings
from ultron.core.errors import DatabaseError, UltronError
from ultron.core.events import EngineChanged, Notice, StateChanged, VaultChanged, VoiceChanged, VoiceModeChanged
from ultron.core.types import CancelToken, EngineKind, ImagePart, Mode, Privacy
from ultron.desktop_control.actions import OpenFile, OpenFolder, OpenWebsite, Origin
from ultron.desktop_control.pilot import Plan
from ultron.desktop_control.pipeline import ConfirmReply, ConfirmRequest
from ultron.interface import screen_share, theme
from ultron.interface.dialogs import (
    ConfirmDialog,
    ConsentDialog,
    CreateVaultDialog,
    PicturePreview,
    PilotDialog,
    RecoveryKeyDialog,
    UnlockDialog,
    YesNoDialog,
)
from ultron.interface.idle import IdleBar, SystemWatch, Tray
from ultron.interface.managers import DocumentManager, HistoryManager, MemoryManager, PermissionManager, link_name
from ultron.interface.reactor import Reactor
from ultron.interface.screen_share import AreaPicker
from ultron.interface.settings_window import SettingsWindow
from ultron.interface.widgets import (
    Banner,
    CommandLine,
    Dot,
    MessageCard,
    Panel,
    SystemPanel,
    Transcript,
    button,
    clock,
    column,
    frame_panel,
    icon_button,
    label,
    retint,
    row,
    scrolling,
    set_icon,
)
from ultron.interface.workers import Bridge, Job
from ultron.knowledge.reader import read_document, read_image
from ultron.orchestration.assistant import ConsentRequest, Reply, TextAttachment, Turn

log = logging.getLogger(__name__)
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
INLINE_LIMIT = 9000
EDGE = 6
MODE_NAMES = {"local": "Local AI", "cloud": "Cloud AI", "auto": "Automatic"}
PROMISES = {
    Mode.LOCAL: "Nothing you type or share goes online.",
    Mode.CLOUD: "Questions go to your provider. Private content asks first.",
    Mode.AUTO: "Private files stay here. Sir is asked first.",
}
DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
STATE_WORDS = {
    "ready": "Standby",
    "listening": "Listening",
    "thinking": "Thinking",
    "speaking": "Speaking",
    "acting": "Working",
    "approval": "Needs approval",
    "offline": "Stopped",
}


class CommandBar(QWidget):
    """The framed bar at the bottom that holds the command line. Its frame lights up while the user can type."""

    def __init__(self, line: QLineEdit) -> None:
        super().__init__()
        self.line = line
        line.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self.update()
        return super().eventFilter(watched, event)

    def paintEvent(self, event: QPaintEvent) -> None:
        p = QPainter(self)
        frame_panel(p, QRectF(self.rect()), alpha=0.9, radius=min(14, theme.current.radius + 4), lit=self.line.hasFocus())
        p.end()


class _Relay(QObject):
    """Moves events from worker threads to the screen thread."""

    state = Signal(object)
    notice = Signal(object)
    vault = Signal(object)
    engine = Signal(object)
    voice = Signal(object)
    voice_mode = Signal(object)
    voice_turn = Signal(str, object)


class MainWindow(QWidget):
    def __init__(self, app: Application) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.app = app
        self.setObjectName("root")
        self.setWindowTitle("ULTRON")
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.cancel = CancelToken()
        self.busy = False
        self.view = "full"  # full, compact or popup
        self.images: list[ImagePart] = []
        self.files: list[TextAttachment] = []
        self.document_ids: list[tuple[int, str]] = []
        self.live: MessageCard | None = None
        self.last_turn: Turn | None = None
        self.settings_window: SettingsWindow | None = None
        self.picker: AreaPicker | None = None
        self.closing = False
        self._live_bridge: Bridge | None = None
        self._full_size = QSize(app.settings.current.ui.width, app.settings.current.ui.height)
        self._online: bool | None = None
        self._speed = ""
        self._used = time.monotonic()
        self._voice_state = "off"
        self._theme_key = ""
        self._backdrop: QPixmap | None = None
        self._backdrop_key: tuple[object, ...] = ()
        self._build()
        self.idle_bar = IdleBar()
        self.idle_bar.mute.connect(self.toggle_mute)
        self.idle_bar.stop.connect(self.stop_voice)
        self.idle_bar.open_window.connect(self.open_full)
        self.tray = Tray(self, self.open_full, self.toggle_mute, self.stop_voice)
        self.watch = SystemWatch(self._pc_state)
        QCoreApplication.instance().installNativeEventFilter(self.watch)  # type: ignore[union-attr]
        self.watch.attach(int(self.idle_bar.winId()))  # this window stays the same for as long as ULTRON runs
        self._connect()
        self.apply_settings()
        self.show_state("ready", "Ready, Sir.")
        self._show_attached()
        self._show_voice_state()
        self.resize(self._full_size)
        self._pulse()

    @property
    def compact(self) -> bool:
        return self.view == "compact"

    # Layout ------------------------------------------------------------------------------------------
    def _build(self) -> None:
        self._build_header()
        self.mic_bar = QFrame()
        self.mic_bar.setObjectName("mic")
        self.mic_text = label("Microphone is on")
        self.mic_mute = button("Mute", self.toggle_mute, "small")
        self.mic_stop = button("Stop listening", self.stop_voice, "small")
        line = row(self.mic_text, self.mic_mute, self.mic_stop)
        line.setStretch(0, 1)
        self.mic_bar.setLayout(line)
        self.mic_bar.layout().setContentsMargins(24, 6, 16, 6)  # type: ignore[union-attr]
        self.mic_bar.hide()
        self.banner = Banner()
        self._build_transcript()
        self._build_centre()
        self._build_readings()
        self._build_command()

        self.middle = QHBoxLayout()
        self.middle.setSpacing(12)
        self.middle.setContentsMargins(20, 6, 20, 0)
        self.middle.addWidget(self.side_left, 4)
        self.middle.addWidget(self.centre, 7)
        self.middle.addWidget(self.side_right)
        root = QVBoxLayout(self)
        root.setContentsMargins(1, 1, 1, 1)
        root.setSpacing(0)
        root.addWidget(self.header)
        root.addWidget(self.mic_bar)
        root.addWidget(self.banner)
        root.addLayout(self.middle, 1)
        root.addWidget(self.footer)
        for widget in (self.header, self.side_left, self.centre, self.side_right, self.footer):
            widget.setMouseTracking(True)
            widget.installEventFilter(self)
        self.setTabOrder(self.input, self.send_button)
        self.input.setFocus()

    def _build_header(self) -> None:
        self.brand = label("", "brand", wrap=False)
        self.brand.setAccessibleName("ULTRON")
        self.mode_button = button("", self._open_mode_menu, "mode")
        self.net = label("", "promise")
        self.brand.setIndent(0)
        self.net.setIndent(0)
        self.names = QWidget()
        self.names.setLayout(column(self.brand, self.mode_button, self.net, spacing=0))
        self.time_text, self.date_text = label("", "clock", wrap=False), label("", "date", wrap=False)
        self.time_text.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.date_text.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.clock = QWidget()
        self.clock.setLayout(column(self.time_text, self.date_text, 1, spacing=1))
        self.gear_button = icon_button("settings", "Settings", self.show_settings)
        self.menu_button = icon_button("menu", "Menu", self._open_menu)
        self.compact_button = icon_button("compact", "Switch to the compact window", self.toggle_compact)
        self.close_button = icon_button("close", "Shut down safely", self._close_clicked)
        self.header = QWidget()
        bar = QHBoxLayout(self.header)
        bar.setContentsMargins(18, 16, 18, 8)
        bar.setSpacing(8)
        bar.addWidget(self.names, 1, Qt.AlignmentFlag.AlignTop)
        bar.addWidget(self.clock, 0, Qt.AlignmentFlag.AlignTop)
        bar.addSpacing(8)
        for item in (self.gear_button, self.menu_button, self.compact_button, self.close_button):
            bar.addWidget(item, 0, Qt.AlignmentFlag.AlignTop)
        self.modes = QMenu(self)
        self.modes.setAccessibleName("AI mode")
        self.mode_actions: dict[str, QAction] = {}
        group = QActionGroup(self)
        for number, (key, text) in enumerate(MODE_NAMES.items(), 1):
            action = self.modes.addAction(f"{text}\tCtrl+{number}")
            action.setCheckable(True)
            action.triggered.connect(lambda _on=False, k=key: self._mode_chosen(k))
            group.addAction(action)
            self.mode_actions[key] = action
        self.menu = QMenu(self)
        self.menu.setAccessibleName("Menu")
        self.menu_actions: dict[str, QAction] = {}
        for name, keys, work in (
            ("New conversation", "Ctrl+N", self.new_conversation),
            ("Conversations", "Ctrl+H", self.show_history),
            ("Memory", "", self.show_memory),
            ("Documents", "", self.show_documents),
            ("Permissions", "", self.show_permissions),
            ("", "", None),
            ("Lock the vault", "Ctrl+L", self._vault_action),
            ("Settings", "Ctrl+,", self.show_settings),
            ("", "", None),
            ("Minimise", "", self.showMinimized),
            ("Shut down safely", "Ctrl+Q", self.close),
        ):
            if work is None:
                self.menu.addSeparator()
                continue
            action = self.menu.addAction(f"{name}\t{keys}" if keys else name)
            action.triggered.connect(lambda _on=False, w=work: w())
            self.menu_actions[name] = action

    def _build_transcript(self) -> None:
        self.transcript = Transcript()
        self.talk = Panel("Transcript", self.transcript, fold_tip="transcript")
        self.side_left = QWidget()
        self.side_left.setLayout(column(self.talk, 1, spacing=0))
        self.side_left.layout().setStretch(0, 1000)  # type: ignore[union-attr]

    def _build_centre(self) -> None:
        self.reactor = Reactor()
        self.reactor.level = self.app.voice.loudness
        self.state_dot = Dot()
        self.state_text = label("", "state", wrap=False)
        self.state_line = QWidget()
        self.state_line.setLayout(row(1, self.state_dot, self.state_text, 1, spacing=10))
        self.stop_button = button("Stop", self.stop, "safe", tip="Stop what I am doing")
        self.stop_button.hide()
        self.unlock_button = button("Unlock the vault", self.ask_vault, "small")
        self.unlock_button.hide()
        self.voice_toggle, self.vision_toggle, self.pilot_toggle = (button("", None, "toggle") for _ in range(3))
        for item, icon, work in (
            (self.voice_toggle, "waves", self.toggle_voice_mode),
            (self.vision_toggle, "eye", self.toggle_vision),
            (self.pilot_toggle, "pilot", self.toggle_pilot),
        ):
            item.setCheckable(True)
            item.setIconSize(QSize(17, 17))
            set_icon(item, icon)
            item.clicked.connect(lambda _on=False, w=work: w())
        self.toggles = QWidget()
        self.toggles.setLayout(row(1, self.voice_toggle, self.vision_toggle, self.pilot_toggle, 1))
        self.centre = QWidget()
        self.centre.setLayout(
            column(
                self.reactor,
                self.state_line,
                row(1, self.stop_button, self.unlock_button, 1),
                self.toggles,
                spacing=8,
                margins=(0, 0, 0, 8),
            )
        )

    def _build_readings(self) -> None:
        self.status = SystemPanel()
        self.system = Panel("System", self.status, fold_tip="system readings")
        self.now_dot, self.now_word = Dot(8), label("", "value", wrap=False)
        beside = QWidget()
        beside.setLayout(row(self.now_dot, self.now_word, spacing=7))
        self.now_text, self.state_note = label("", "value"), label("", "small")
        self.now_rule = QFrame()
        self.now_rule.setFixedWidth(2)
        now = QWidget()
        now.setLayout(row(self.now_rule, column(self.now_text, self.state_note, spacing=3), spacing=10))
        self.now = Panel("Now", now, beside=beside, fold_tip="current task")
        self.side_right = QWidget()
        inner = QWidget()
        inner.setLayout(column(self.system, self.now, 1, spacing=14, margins=(0, 0, 2, 0)))
        self.side_right.setLayout(column(scrolling(inner)))

    def _build_command(self) -> None:
        self.input = CommandLine()
        self.input.returnPressed.connect(self.send)
        self.input.textEdited.connect(lambda _t: self._popup_used())
        self.send_button = icon_button("send", "Send", self.send)
        self.mic_button = icon_button("mic", "Talk now", self.toggle_voice)
        self.mic_button.setCheckable(True)
        self.picture_button = icon_button("picture", "Add a picture, file or document", self._open_attach_menu)
        self.attach_menu = QMenu(self)
        self.attach_menu.setAccessibleName("Add to the question")
        for name, work in (
            ("Attach a file or picture\tCtrl+O", self.attach),
            ("Share an area of the screen", self.share_screen),
            ("Ask my documents", self.show_documents),
        ):
            self.attach_menu.addAction(name).triggered.connect(lambda _on=False, w=work: w())
        self.command_bar = CommandBar(self.input)
        line = row(self.mic_button, self.picture_button, self.input, self.send_button, spacing=8)
        line.setContentsMargins(9, 9, 9, 9)
        self.command_bar.setLayout(line)
        self.command_bar.setMaximumWidth(1100)
        self.attached = QWidget()
        self.attached_row = QHBoxLayout(self.attached)
        self.attached_row.setContentsMargins(0, 0, 0, 8)
        self.attached.hide()
        self.footer = QWidget()
        self.footer.setLayout(column(self.attached, row(1, self.command_bar, 1, spacing=0), spacing=0, margins=(20, 6, 20, 18)))
        self._spread_command((1, 3, 1))

    def _spread_command(self, parts: tuple[int, int, int]) -> None:
        """In the whole window the bar takes the middle; the empty space on both sides is shared equally."""
        inner = self.footer.layout().itemAt(1).layout()  # type: ignore[union-attr]
        for index, part in enumerate(parts):
            inner.setStretch(index, part)  # type: ignore[union-attr]

    def _connect(self) -> None:
        self.relay = _Relay()
        bus = self.app.bus
        for kind, signal in (
            (StateChanged, self.relay.state),
            (Notice, self.relay.notice),
            (VaultChanged, self.relay.vault),
            (EngineChanged, self.relay.engine),
            (VoiceChanged, self.relay.voice),
            (VoiceModeChanged, self.relay.voice_mode),
        ):
            bus.subscribe(kind, signal.emit)
        self.relay.state.connect(lambda e: self.show_state(e.state, e.text))
        self.relay.notice.connect(lambda e: self.notice(e.text))
        self.relay.vault.connect(lambda _e: self._vault_changed())
        self.relay.engine.connect(lambda e: self.state_note.setText(self.app.personality.localise(e.text)))
        self.relay.voice.connect(lambda _e: self._show_voice_state())
        self.relay.voice_mode.connect(self._voice_mode_changed)
        self.relay.voice_turn.connect(self._show_voice_turn)
        self.app.voice_ui = self._voice_bridge
        self.app.on_voice_turn = lambda text, reply: self.relay.voice_turn.emit(text, reply)
        self.app.settings.on_change(lambda _s: QTimer.singleShot(0, self, self.apply_settings))
        self.timer = QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self._pulse)
        self.timer.start()
        self.stream_timer = QTimer(self)
        self.stream_timer.setSingleShot(True)
        self.stream_timer.setInterval(60)
        self.stream_timer.timeout.connect(self._stream)
        for keys, action in (
            ("Escape", self.stop),
            ("Ctrl+N", self.new_conversation),
            ("Ctrl+H", self.show_history),
            ("Ctrl+M", self.toggle_voice),
            ("Ctrl+Shift+M", self.toggle_voice_mode),
            ("Ctrl+1", lambda: self._mode_chosen("local")),
            ("Ctrl+2", lambda: self._mode_chosen("cloud")),
            ("Ctrl+3", lambda: self._mode_chosen("auto")),
            ("Ctrl+,", self.show_settings),
            ("Ctrl+O", self.attach),
            ("Ctrl+L", self._vault_action),
            ("Ctrl+Q", self.close),
            ("Ctrl+K", self.toggle_compact),
        ):
            QShortcut(QKeySequence(keys), self, activated=action)  # type: ignore[call-overload]

    # Settings and status -------------------------------------------------------------------------------
    def apply_settings(self) -> None:
        s = self.app.settings.current
        app = QApplication.instance()
        look = (s.ui.theme, s.ui.text_scale)
        if isinstance(app, QApplication) and (app.property("look") != look or self._theme_key != s.ui.theme):
            themes, _refused = theme.find(self.app.paths.themes)
            theme.use(themes.get(s.ui.theme, themes[theme.DEFAULT]))
            app.setProperty("look", look)
            self._theme_key = s.ui.theme
            theme.apply(app, s.ui.text_scale)
            self._retint()
            wide = min(s.ui.text_scale, 150) / 100
            self.side_left.setMinimumWidth(round(290 * wide))
            self.side_right.setFixedWidth(round(300 * wide))
            QTimer.singleShot(0, self, self._fit)
        self.mode_actions[s.mode].setChecked(True)
        reduced = s.ui.reduced_motion == "on" or (s.ui.reduced_motion == "system" and windows_reduces_motion())
        self.reactor.set_reduced_motion(reduced)
        self._set_on_top(s.ui.always_on_top or self.view == "popup")
        name = theme.capitals(MODE_NAMES[s.mode])
        self.mode_button.setText(f"NEURAL INTERFACE · {name}" if theme.current.capitals else name)
        self.mode_button.setAccessibleName(f"AI mode: {MODE_NAMES[s.mode]}. Press to change it.")
        self.mode_button.setToolTip("Choose where questions are answered")
        self.net.setText(self.app.personality.localise(PROMISES[s.mode]))
        self.input.setPlaceholderText("Type a command…")
        self._pilot_text()

    def _retint(self) -> None:
        """Puts the current theme into everything that does not take its colours from the style sheet."""
        self._backdrop = None
        self.brand.setText("U·L·T·R·O·N" if theme.current.capitals else "ULTRON")
        for panel in (self.talk, self.system, self.now):
            panel.retitle()
        self.status.retitle()
        self.now_rule.setStyleSheet(f"background: {theme.current.bright};")
        self.reactor.retint()
        scale = self.app.settings.current.ui.text_scale
        retint(self, scale)
        retint(self.idle_bar, scale)
        self.state_text.setText(theme.capitals(STATE_WORDS.get(self.reactor.state, "Standby")))
        self._show_voice_state()
        self._show_attached()
        self._pilot_text()
        for card in self.transcript.cards():
            card.set_who(card.whole_name)
            card.set_text(card.text, plain=card.role == "user")
        self.update()

    def _set_on_top(self, on: bool) -> None:
        if bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) != on:
            shown = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
            if shown:
                self.show()

    def _pilot_text(self) -> None:
        on = self.app.pilot.enabled
        self.pilot_toggle.setChecked(on)
        self._pill(self.pilot_toggle, "Pilot on" if on else "Pilot mode", f"Pilot mode: {'on' if on else 'off'}")

    def _pill(self, item: QPushButton, text: str, spoken: str) -> None:
        item.setText(f" {theme.capitals(text)}")
        item.setAccessibleName(spoken)
        retint(self.centre)

    def _pulse(self) -> None:
        now = time.localtime()
        self.time_text.setText(time.strftime("%I:%M %p", now))
        self.date_text.setText(f"{DAYS[now.tm_wday]}, {MONTHS[now.tm_mon - 1]} {now.tm_mday}")
        reading = self.app.monitor.read()
        self.reactor.set_readings(reading.cpu_percent, reading.ram_percent)
        s, put = self.app.settings.current, self.status.set
        put("CPU", f"{reading.cpu_percent:.0f}%")
        self.status.cpu_line.add(reading.cpu_percent)
        put("RAM", f"{reading.ram_used_gb:.1f} / {reading.ram_total_gb:.1f} GB")
        self.status.ram_line.set(reading.ram_percent)
        provider = PROVIDERS[s.cloud.provider].name
        local = self.app.local.model_name
        put("Model", {Mode.LOCAL: local, Mode.CLOUD: f"Cloud / {provider}", Mode.AUTO: f"Auto / {local}"}[s.mode])
        put("Speed", self._speed or "No answer yet")
        put("Ears", self._ears())
        put(
            "Voice", "Off in Local AI" if s.mode is Mode.LOCAL else PROVIDERS[s.voice.tts_provider].name if s.voice.speak_replies else "Off"
        )
        minutes = int((time.time() - self.app.started) / 60)
        put("Uptime", f"{minutes}m" if minutes < 60 else f"{minutes // 60}h {minutes % 60}m")
        put("ULTRON", f"{reading.own_ram_mb:.0f} MB")
        put("Engine", self.app.local.status())
        ready = self.app.vault.unlocked and self.app.cloud.ready()
        put(
            "Provider",
            "Off in Local AI"
            if s.mode is Mode.LOCAL
            else f"{provider}, {'ready' if ready else 'no key' if self.app.vault.unlocked else 'locked'}",
        )
        online = network_connected()
        put("Internet", {True: "Connected", False: "Not connected", None: "Unknown"}[online])
        with contextlib.suppress(DatabaseError):  # the database is closed for a moment while the vault opens or ULTRON stops
            put("Cloud cost", f"${self.app.ledger.month().cost_usd:.2f} this month")
        put(
            "Vault",
            f"Locks in {max(1, round(self.app.seconds_to_lock() / 60))} min"
            if self.app.vault.unlocked
            else ("Locked" if self.app.vault.exists else "Not created"),
        )
        self.app.voice_mode.check()
        self.app.lock_if_idle()
        self._close_quiet_popup()

    def _ears(self) -> str:
        if self.app.voice.active:
            return "Listening"
        return {"off": "Off", "muted": "Muted", "paused": "Paused", "starting": "Starting"}.get(
            self.app.voice_mode.state, "Waiting for the phrase" if self.app.voice_mode.microphone else "Closed"
        )

    def show_state(self, state: str, text: str) -> None:
        self.reactor.set_state(state)
        word = STATE_WORDS.get(state, "Standby")
        colour = {"approval": theme.current.warning, "offline": theme.current.quiet}.get(state, theme.current.bright)
        self.state_dot.set(colour)
        self.now_dot.set(colour if state != "ready" else theme.current.quiet)
        self.state_text.setText(theme.capitals(word))
        self.now_word.setText(word.lower())
        idle = state == "ready"
        self.now_text.setText("Nothing yet. Ask me to do something, Sir." if idle else self.app.personality.localise(text))
        if idle:
            self.now_text.setText(self.app.personality.localise(self.now_text.text()))
            self.state_note.setText("")

    def notice(self, text: str) -> None:
        self.banner.show_text(self.app.personality.localise(text))

    # Sending -------------------------------------------------------------------------------------------
    def send(self) -> None:
        text = self.input.text().strip()
        if not text and (self.images or self.files):
            text = "What do you see in this picture?" if self.images else "Please explain this file."
        if not text or self.busy:
            return
        self.input.remember(text)
        self.input.clear()
        turn = Turn(
            text,
            images=tuple(self.images),
            files=tuple(self.files),
            use_documents=bool(self.document_ids),
            documents=tuple(i for i, _ in self.document_ids),
        )
        shown = text + "".join(
            f"\n[{name}]" for name in [i.name for i in self.images] + [f.name for f in self.files] + [n for _, n in self.document_ids]
        )
        self.images, self.files = [], []
        self._show_attached()
        self.transcript.add(MessageCard("user", self.app.personality.localise(f"You, {clock(time.time())}"), shown))
        self.run_turn(turn)

    def run_turn(self, turn: Turn) -> None:
        if self.busy:
            return
        if turn.origin is not Origin.SPOKEN:
            self._popup_used()
            if not self.app.voice_mode.on:
                self.app.voice.stop()
        self.last_turn = turn
        self._begin()
        bridge = self._bridge(self.cancel)

        def work(_job: Job) -> Reply:
            with self.app.turn_lock:
                return self.app.assistant.handle(turn, bridge, self.cancel)

        job = Job(work)
        self._job, self._live_bridge = job, bridge
        job.done.connect(self._finished)
        job.failed.connect(lambda text: self._finished(Reply(text, EngineKind.DEVICE, error=True)))
        job.start()

    def run_plan(self, plan: Plan) -> None:
        if self.busy:
            return
        self.transcript.add(MessageCard("user", self.app.personality.localise(f"You, {clock(time.time())}"), f"Run the plan “{plan.name}”"))
        self._begin()
        bridge = self._bridge(self.cancel)
        job = Job(lambda _j: self.app.assistant.run_plan(plan, bridge, self.cancel))
        self._job, self._live_bridge = job, bridge
        job.done.connect(self._finished)
        job.failed.connect(lambda text: self._finished(Reply(text, EngineKind.DEVICE, error=True)))
        job.start()

    def _begin(self) -> None:
        self.app.touch()
        self.busy = True
        self.cancel = CancelToken()
        self.send_button.setEnabled(False)
        self.stop_button.show()
        self.live = None
        self._live_bridge = None

    def _bridge(self, cancel: CancelToken) -> Bridge:
        bridge = Bridge(cancel)
        bridge.text.connect(self._text_waiting)
        bridge.asked.connect(self._answer)
        bridge.step.connect(lambda n, total, text: self.state_note.setText(f"Step {n} of {total}: {text}"))
        return bridge

    def _voice_bridge(self) -> Bridge:
        """Made on the voice thread, then moved here, so that questions appear on the screen."""
        bridge = Bridge(self.app.voice._cancel)
        bridge.moveToThread(self.thread())
        bridge.asked.connect(self._answer, Qt.ConnectionType.QueuedConnection)
        self._voice_asks = bridge
        return bridge

    def _text_waiting(self) -> None:
        if not self.stream_timer.isActive():
            self.stream_timer.start()

    def _stream(self) -> None:
        """Shows the text that arrived since the last time, a few times a second."""
        piece = self._live_bridge.take_text() if self.busy and self._live_bridge is not None else ""
        if not piece:
            return
        if self.live is None:
            self.live = MessageCard("assistant", "ULTRON", "", plain=True)
            self.transcript.add(self.live)
        self.live.append_text(piece)

    def _answer(self, question: Any) -> None:
        """A worker asks; the user answers. Closing the window or pressing Escape always means no."""
        payload = question.payload
        dialog: QDialog
        if isinstance(payload, ConfirmRequest):
            dialog = ConfirmDialog(self, payload)
            self._run_dialog(dialog)
            question.answer = dialog.reply() if not self.cancel.cancelled else ConfirmReply(False)
        elif isinstance(payload, ConsentRequest):
            dialog = ConsentDialog(self, payload)
            question.answer = self._run_dialog(dialog)
        elif isinstance(payload, Plan):
            limits = self.app.settings.current.pilot
            question.answer = self._run_dialog(PilotDialog(self, payload, limits.max_steps, limits.max_seconds))
        question.ready.set()

    def _run_dialog(self, dialog: QDialog) -> bool:
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _finished(self, reply: Reply) -> None:
        self._stream()
        self.busy = False
        self.send_button.setEnabled(True)
        self.stop_button.hide()
        self.app.touch()
        card = self.live or MessageCard("assistant", "ULTRON", "")
        if self.live is None:
            self.transcript.add(card)
        self.live = None
        self._fill_card(card, reply)
        if reply.internal:
            self._internal(reply.internal)
        self.input.setFocus()

    def _fill_card(self, card: MessageCard, reply: Reply) -> None:
        how = {EngineKind.LOCAL: "local AI", EngineKind.CLOUD: reply.model or "cloud AI", EngineKind.DEVICE: "on this PC"}[reply.engine]
        card.set_who(f"ULTRON, {how}, {clock(time.time())}")
        if speed := reply.timings.get("predicted_per_second"):
            self._speed = f"{speed:.0f} tokens/sec" if speed >= 10 else f"{speed:.1f} tokens/sec"
            self.status.set("Speed", self._speed)
        card.set_text(reply.text)
        card.link.connect(self.open_link)
        if reply.outcome is not None and reply.outcome.ok and reply.outcome.verified and not reply.outcome.found:
            card.add(label("Checked on this PC", "good"))
        if reply.privacy is Privacy.PRIVATE:
            card.add(label("Private. Follow-up questions stay private too.", "small"))
        if reply.sources:
            self._add_sources(card, reply)
        if reply.outcome is not None:
            self._add_outcome(card, reply)
        if reply.memory_request or reply.memory_suggestion:
            self._add_memory(card, reply.memory_request or reply.memory_suggestion, asked=bool(reply.memory_request))
        buttons = []
        if not reply.error and reply.engine is not EngineKind.DEVICE:
            buttons.append(button("Copy", card.copy, "small"))
        turn = self.last_turn
        if reply.offer_cloud and turn is not None:
            buttons.append(button("Ask the cloud instead", lambda: self._again(turn, cloud=True), "small"))
        if reply.offer_local and turn is not None:
            buttons.append(button("Use the local AI", lambda: self._again(turn, cloud=False), "small"))
        if buttons:
            card.add(row(*buttons, 1))

    def _again(self, turn: Turn, *, cloud: bool) -> None:
        if self.busy:
            return
        if cloud:
            self.run_turn(Turn(turn.text, turn.origin, turn.images, turn.files, turn.use_documents, turn.documents, ask_cloud=True))
        else:
            self.run_turn(Turn(turn.text, turn.origin, turn.images, turn.files, turn.use_documents, turn.documents, ask_local=True))

    def _add_sources(self, card: MessageCard, reply: Reply) -> None:
        box = QWidget()
        inner = column(
            *[
                label(f"[{i}] {p.place}\n{p.text[:420]}{'…' if len(p.text) > 420 else ''}", "small", selectable=True)
                for i, p in enumerate(reply.sources, 1)
            ],
            spacing=10,
        )
        box.setLayout(inner)
        box.hide()
        places = list(dict.fromkeys(p.place for p in reply.sources))
        toggle = button(
            f"Sources: {'; '.join(places[:3])}{' and more' if len(places) > 3 else ''}",
            lambda: box.setVisible(not box.isVisible()),
            "small",
            tip="Show the passages I used",
        )
        toggle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        card.add(toggle)
        card.add(box)

    def _add_outcome(self, card: MessageCard, reply: Reply) -> None:
        outcome = reply.outcome
        if outcome is None:
            return
        for item in outcome.found[:6]:
            path = item.path
            card.add(label(f"{path.name}\n{path.parent}", "small", selectable=True))
            card.add(
                row(
                    button("Open", partial(self.do_action, OpenFile(path=str(path))), "small"),
                    button("Open its folder", partial(self.do_action, OpenFolder(path=str(path.parent))), "small"),
                    1,
                )
            )
        if outcome.needs == "link":
            card.add(row(button(f"Link “{outcome.name[:30]}”", lambda: self._link_and_retry(outcome.name), "small"), 1))
        elif outcome.needs == "search_folder":
            card.add(row(button("Choose a folder", self._search_folder_and_retry, "small"), 1))

    def _link_and_retry(self, name: str) -> None:
        if link_name(self, self.app, name) and self.last_turn is not None:
            self.run_turn(self.last_turn)

    def _search_folder_and_retry(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a folder I may search")
        if folder:
            self.app.permissions.add_search_folder(Path(folder))
            if self.last_turn is not None:
                self.run_turn(self.last_turn)

    def _add_memory(self, card: MessageCard, text: str, *, asked: bool) -> None:
        box = QFrame()
        box.setObjectName("card")
        field = QLineEdit(text)
        field.setAccessibleName("What to remember")

        def keep() -> None:
            if field.text().strip():
                self.app.memories.add(field.text())
                box.setEnabled(False)
                note.setText("Remembered. You can change it in Memory.")

        note = label("Shall I remember this?" if not asked else "Approve to remember:", "small")
        box.setLayout(
            column(
                note, field, row(button("Remember", keep, "small"), button("No", box.hide, "small"), 1), spacing=8, margins=(12, 10, 12, 10)
            )
        )
        card.add(box)

    def do_action(self, action: Any) -> None:
        """An action started by a click. It follows the same permission path as a typed command."""
        if self.busy:
            return
        self._begin()
        bridge = self._bridge(self.cancel)

        def work(_job: Job) -> Reply:
            outcome = self.app.actions.run(action, Origin.CLICKED, bridge.confirm, self.cancel)
            self.app.bus.publish(StateChanged("ready", "Ready, Sir."))
            return Reply(self.app.personality.localise(outcome.message), EngineKind.DEVICE, outcome=outcome)

        job = Job(work)
        self._job, self._live_bridge = job, bridge
        job.done.connect(self._finished)
        job.failed.connect(lambda text: self._finished(Reply(text, EngineKind.DEVICE, error=True)))
        job.start()

    def open_link(self, address: str) -> None:
        """Links in replies are never opened directly. The full address is always shown first."""
        self.do_action(OpenWebsite(address=address))

    def stop(self) -> None:
        self.cancel.cancel()
        if self.app.voice_mode.on:
            self.app.voice_mode.finish()  # back to waiting; the switch and the Stop button turn Voice Mode off
        else:
            self.app.voice.stop()
        if self.busy:
            self.state_note.setText(self.app.personality.localise("Stopping, Sir."))

    def _internal(self, name: str) -> None:
        if name == "hands_free":
            if not self.app.voice_mode.on:
                self.toggle_voice_mode()
        elif name == "stop_listening":
            self.stop_voice()
        elif name == "goodbye":
            self.app.voice_mode.finish()
        elif name == "lock":
            self.lock()
        elif name == "new_chat":
            self.transcript.clear()

    # Voice ---------------------------------------------------------------------------------------------
    def toggle_voice(self) -> None:
        """Talk now: listen at once, without the phrase."""
        self.mic_button.setChecked(self.app.voice.active)
        if self.app.voice.active:
            self.stop()
            return
        if problem := self.app.voice.problem():
            self.notice(problem)
            return
        if self.app.voice_mode.on:
            self.app.voice_mode.unmute()
            self.app.voice_mode.talk()
            return
        job = Job(lambda _j: self.app.voice.start())
        job.failed.connect(self.notice)
        job.start()

    def toggle_voice_mode(self) -> None:
        """Hands-Free: wait for "Hey, ULTRON", in the small bar."""
        self.voice_toggle.setChecked(self.app.voice_mode.on)
        if self.app.voice_mode.on:
            self.stop_voice()
            return
        job = Job(lambda _j: self.app.voice_mode.start())
        job.failed.connect(self.notice)
        job.start()

    def toggle_mute(self) -> None:
        mode = self.app.voice_mode
        if not mode.on:
            self.stop_voice()
        elif "muted" in mode.holds:
            mode.unmute()
        else:
            mode.mute()

    def stop_voice(self) -> None:
        """Closes the microphone completely, however it was opened."""
        self.app.voice_mode.stop()
        self.app.voice.stop()

    def _pc_state(self, what: str, on: bool) -> None:
        """Sleep and a locked PC close the microphone. A talk that was going on does not continue by itself."""
        mode = self.app.voice_mode
        if on:
            self.app.voice.stop()
            mode.hold(what)
        else:
            mode.release(what)

    def _show_voice_state(self) -> None:
        mode, active = self.app.voice_mode, self.app.voice.active
        self.voice_toggle.setChecked(mode.on)
        self._pill(self.voice_toggle, "Hands-Free on" if mode.on else "Hands-Free", f"Hands-Free Voice Mode: {'on' if mode.on else 'off'}")
        self.mic_button.setChecked(active)
        set_icon(self.mic_button, "mic")
        name = PROVIDERS[self.app.settings.current.voice.stt_provider].name
        if active:
            text = f"Microphone is on. What you say goes to {name}."
        else:
            text = f"Microphone is on. {mode.words()}" if mode.microphone else f"Microphone is off. {mode.words()}"
        self.mic_text.setText(text)
        self.mic_mute.setVisible(mode.on)
        self.mic_mute.setText("Unmute" if "muted" in mode.holds else "Mute")
        self.mic_stop.setText("Turn off" if mode.on else "Stop listening")
        self.mic_bar.setVisible(active or mode.on)
        self.idle_bar.show_state(mode.state, mode.words(), mode.microphone)
        self.tray.show_state(mode.state, mode.microphone)
        self.status.set("Ears", self._ears())

    def _voice_mode_changed(self, event: VoiceModeChanged) -> None:
        before, self._voice_state = self._voice_state, event.state
        self._used = time.monotonic()
        waiting = ("starting", "idle", "muted", "paused")
        self._show_voice_state()
        if self.closing:
            return
        if event.state in ("active", "typing"):
            if self.view == "popup" or not self.isVisible() or self.isMinimized():
                self.show_popup()
            else:
                self.raise_()  # the big window may be behind another program
            if event.state == "typing":
                self.show_state("ready", "")
                self.activateWindow()
                self.input.setFocus()
        elif event.state in waiting and (before == "off" or self.view == "popup"):
            self.hide_to_bar()
        elif event.state == "off":
            self.idle_bar.hide()
            if self.view == "popup" or not self.isVisible():
                self.open_full()

    # The small bar, the popup and the whole window -----------------------------------------------------
    def hide_to_bar(self) -> None:
        """Only the small bar stays on the screen. The big window and its movement are gone until they are needed."""
        for dialog in QApplication.topLevelWidgets():
            if isinstance(dialog, QDialog) and dialog.isVisible():
                return  # the user is busy with a question or with Settings
        self.hide()
        self.show_state("ready", "")
        self.idle_bar.show()

    def show_popup(self) -> None:
        self.idle_bar.hide()
        self._set_view("popup")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.showNormal()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.raise_()

    def open_full(self) -> None:
        self.idle_bar.hide()
        self._set_view("full")
        self.showNormal()
        self.activateWindow()
        self.input.setFocus()

    def _popup_used(self) -> None:
        """The user types, so nobody needs to listen."""
        self._used = time.monotonic()
        if self.app.voice_mode.state == "active":
            self.app.voice_mode.type_instead()

    def _close_quiet_popup(self) -> None:
        limit = max(20, self.app.settings.current.voice.follow_up_seconds)
        if self.app.voice_mode.state != "typing" or self.busy or self.input.text() or time.monotonic() - self._used < limit:
            return
        if QApplication.activeModalWidget() is None:
            self.app.voice_mode.finish()

    def _close_clicked(self) -> None:
        if self.view == "popup":
            self.app.voice_mode.finish()
        else:
            self.close()

    def _show_voice_turn(self, text: str, reply: Reply) -> None:
        self.last_turn = Turn(text, Origin.SPOKEN)
        self.transcript.add(MessageCard("user", self.app.personality.localise(f"You, spoken, {clock(time.time())}"), text))
        card = MessageCard("assistant", "ULTRON", "")
        self.transcript.add(card)
        self._fill_card(card, reply)

    # Vision and files ----------------------------------------------------------------------------------
    def toggle_vision(self) -> None:
        if self.images:
            self.images = []
            self._show_attached()
        else:
            self.vision_toggle.setChecked(False)
            self.share_screen()

    def share_screen(self) -> None:
        if self.busy or self.picker is not None:
            return
        screen = self.screen() or QGuiApplication.primaryScreen()
        self.hide()
        self.picker = AreaPicker(screen)
        self.picker.picked.connect(lambda area: QTimer.singleShot(180, self, lambda: self._captured(area)))
        self.picker.cancelled.connect(self._capture_over)
        self.picker.show()
        self.picker.activateWindow()
        self.picker.setFocus()

    def _capture_over(self) -> None:
        self.picker = None
        self.show()
        self.activateWindow()

    def _captured(self, area: QRect) -> None:
        screen = self.picker.shown_on if self.picker else QGuiApplication.primaryScreen()
        data = screen_share.png(screen_share.grab(screen, area))
        self._capture_over()
        self._load(lambda job: read_image(data, "Shared screen area", job.cancel), self._preview)

    def _preview(self, image: ImagePart) -> None:
        dialog = PicturePreview(self, image, retake=lambda: None)
        if self._run_dialog(dialog):
            self.images.append(image)
            self._show_attached()
        elif dialog.again:
            self.share_screen()

    def attach(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(
            self,
            "Attach files",
            "",
            "Files I can read (*.pdf *.docx *.txt *.md *.csv *.py *.js *.html *.json *.png *.jpg *.jpeg *.webp *.bmp *.gif);;All files (*.*)",
        )
        self.attach_files([Path(n) for n in names])

    def attach_files(self, paths: list[Path]) -> None:
        def work(job: Job) -> list[tuple[str, Any]]:
            found: list[tuple[str, Any]] = []
            for path in paths[:8]:
                if path.suffix.lower() in IMAGE_TYPES:
                    found.append(("image", read_image(path, cancel=job.cancel)))
                    continue
                content = read_document(path, job.cancel)
                if len(content.text) <= INLINE_LIMIT:
                    found.append(("file", TextAttachment(path.name, content.text)))
                else:  # long files are indexed, so the best passages can be found
                    found.append(("document", (self.app.documents.add(path, job.cancel), path.name)))
            return found

        def done(found: list[tuple[str, Any]]) -> None:
            lists: dict[str, list[Any]] = {"image": self.images, "file": self.files, "document": self.document_ids}
            for kind, item in found:
                lists[kind].append(item)
            self._show_attached()

        if paths:
            self._load(work, done)

    def _load(self, work: Any, done: Any) -> None:
        self.state_note.setText("Reading the file.")
        job = Job(work)
        job.done.connect(done)
        job.failed.connect(self.notice)
        job.ended.connect(lambda: self.state_note.setText(""))
        job.start()

    def _show_attached(self) -> None:
        while (item := self.attached_row.takeAt(0)) is not None:
            if (widget := item.widget()) is not None:
                widget.deleteLater()
        entries: list[tuple[str, list[Any], Any]] = [
            *((i.name, self.images, i) for i in self.images),
            *((f.name, self.files, f) for f in self.files),
            *((d[1], self.document_ids, d) for d in self.document_ids),
        ]
        for name, owner, entry in entries:
            self.attached_row.addWidget(button(f"{name[:40]}  ×", self._remover(owner, entry), "small", tip=f"Remove {name}"))
        self.attached_row.addWidget(label("Private. I ask before any of this goes online.", "small", wrap=False))
        self.attached_row.addStretch(1)
        self.attached.setVisible(bool(entries))
        self.vision_toggle.setChecked(bool(self.images))
        count = f"{len(self.images)} picture{'s' if len(self.images) > 1 else ''}"
        self._pill(
            self.vision_toggle, f"Vision: {count}" if self.images else "Vision mode", f"Vision mode: {count if self.images else 'off'}"
        )

    def _remover(self, owner: list[Any], entry: Any) -> Callable[[], None]:
        def remove() -> None:
            owner.remove(entry)
            self._show_attached()

        return remove

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: Any) -> None:
        self.attach_files([Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()])

    # Other windows -------------------------------------------------------------------------------------
    def new_conversation(self) -> None:
        if self.busy:
            return
        self.app.assistant.new_conversation()
        self.transcript.clear()
        self.document_ids = []
        self._show_attached()
        self.greet()

    def show_history(self) -> None:
        manager = HistoryManager(self, self.app)
        manager.opened.connect(self.open_conversation)
        manager.removed.connect(self._conversation_removed)
        manager.exec()

    def _conversation_removed(self, number: int | None) -> None:
        if number is None or number == self.app.assistant.conversation:
            self.transcript.clear()
        self.app.assistant.forget_turns_of(number)

    def open_conversation(self, number: int) -> None:
        if self.busy:
            return
        self.app.assistant.resume(number)
        self.transcript.clear()
        for m in self.app.history.messages(number):
            if m.role == "user":
                self.transcript.add(MessageCard("user", self.app.personality.localise(f"You, {clock(m.created)}"), m.content))
            else:
                self.transcript.add(MessageCard("assistant", f"ULTRON, {m.meta.get('model') or m.engine}, {clock(m.created)}", m.content))

    def show_memory(self) -> None:
        MemoryManager(self, self.app).exec()

    def show_documents(self) -> None:
        manager = DocumentManager(self, self.app)
        manager.chosen.connect(self._use_document)
        manager.exec()

    def _use_document(self, item: dict[str, Any]) -> None:
        if (item["id"], item["name"]) not in self.document_ids:
            self.document_ids.append((item["id"], item["name"]))
        self._show_attached()
        self.input.setFocus()

    def show_permissions(self) -> None:
        PermissionManager(self, self.app).exec()

    def show_settings(self, tab: str = "General") -> None:
        window = SettingsWindow(self, self.app, tab)
        self.settings_window = window
        window.vault_wanted.connect(self.ask_vault)
        window.lock_wanted.connect(self.lock)
        window.data_replaced.connect(self._data_replaced)
        window.run_plan.connect(self.run_plan)
        window.exec()
        self.settings_window = None
        self._pulse()

    def toggle_pilot(self) -> None:
        self._pilot_text()
        if not self.app.pilot.released():
            self.notice("Pilot is locked in this build, Sir, because its safety tests are not recorded as passed.")
            return
        on = self.app.pilot.enabled
        if not on and not self._run_dialog(
            YesNoDialog(
                self,
                "Switch Pilot on, Sir?",
                "Pilot runs short plans that you approve step by step in one list. It can open things, close apps and "
                "search the web. It cannot type, click, delete, install or change settings. Escape stops it.",
                "Switch on",
                "Not now",
            )
        ):
            return
        self.app.settings.update(lambda s: setattr(s.pilot, "enabled", not on))
        self._pilot_text()

    def _mode_chosen(self, key: str) -> None:
        self.app.set_mode(Mode(key))
        self._pulse()

    def _open_mode_menu(self) -> None:
        self.modes.exec(self.mode_button.mapToGlobal(QPoint(0, self.mode_button.height() + 4)))

    def _open_menu(self) -> None:
        self.menu_actions["Lock the vault"].setText(("Lock the vault" if self.app.vault.unlocked else "Open the vault") + "\tCtrl+L")
        self.menu.exec(self.menu_button.mapToGlobal(QPoint(0, self.menu_button.height() + 4)))

    def _open_attach_menu(self) -> None:
        self.attach_menu.exec(self.picture_button.mapToGlobal(QPoint(0, -self.attach_menu.sizeHint().height() - 6)))

    def _vault_action(self) -> None:
        if self.app.vault.unlocked:
            self.lock()
        else:
            self.ask_vault()

    # Vault ---------------------------------------------------------------------------------------------
    def ask_vault(self) -> None:
        if self.app.vault.exists:
            self._run_dialog(UnlockDialog(self, self.app.unlock, self.app.unlock_with_recovery))
            return
        dialog = CreateVaultDialog(self, self.app.create_vault)
        if self._run_dialog(dialog):
            RecoveryKeyDialog(self, dialog.recovery).exec()
            dialog.recovery = ""

    def lock(self) -> None:
        self.app.lock()

    def _vault_changed(self) -> None:
        self.transcript.clear()
        self.input.forget()
        self.images, self.files, self.document_ids = [], [], []
        self._show_attached()
        self.greet()
        if self.settings_window is not None:
            self.settings_window.refresh()
        self._pulse()
        self._fit()
        if self.app.vault.unlocked and self.view == "popup" and self.app.voice_mode.state == "typing":
            self.app.voice_mode.talk()  # the user said the phrase, and then opened the vault

    def _data_replaced(self) -> None:
        self._vault_changed()
        self.notice("The backup is restored, Sir. Please unlock the vault with the password from that backup.")
        QTimer.singleShot(0, self, self.ask_vault)

    def greet(self) -> None:
        hour = time.localtime().tm_hour
        part = "morning" if 5 <= hour < 12 else "afternoon" if 12 <= hour < 18 else "evening"
        text = f"Good {part}, Sir. How may I help?"
        if not self.app.vault.unlocked:
            text += "\n\nThe vault is not open, so I will forget this conversation when I close."
        if not self.app.local.ready() and not self.app.cloud.ready():
            text += "\n\nNo AI is set up yet. Please add a local model or a cloud key in Settings."
        card = MessageCard("assistant", f"ULTRON, {clock(time.time())}", self.app.personality.localise(text))
        self.transcript.add(card)

    def first_run(self) -> None:
        """Offers the vault at start. Everything else can wait."""
        for text in self.app.settings.notices:
            self.notice(text)
        if self.app.unclean_start:
            self.notice("I was closed suddenly last time, Sir. I will check my database when you unlock the vault.")
        self.greet()
        self.ask_vault()
        if not self.app.settings.current.first_run_done:
            self._approve_starter()
            self.app.settings.update(lambda s: setattr(s, "first_run_done", True))

    def _approve_starter(self) -> None:
        """The small model that comes with ULTRON is approved once, and only if its fingerprint is the published one."""
        listed = {(c.file.lower(), c.size) for c in self.app.models.catalog}
        found = self.app.models.scan(fresh=False)
        starter = next((r for r in found if not r.approved and (r.path.name.lower(), r.size) in listed), None)
        if starter is None or any(r.approved for r in found):
            return
        job = Job(lambda j: self.app.models.approve(starter.path, stop=lambda: j.cancel.cancelled))
        job.done.connect(
            lambda _r: self.notice(
                "My small starter model is ready, Sir. For much better answers, please add the recommended one in Settings."
            )
        )
        job.failed.connect(self.notice)
        job.start()

    # Window behaviour ----------------------------------------------------------------------------------
    def toggle_compact(self) -> None:
        self._set_view("compact" if self.view == "full" else "full")

    def _set_view(self, view: str) -> None:
        if view == self.view:
            return
        if self.view == "full":
            self._full_size = self.size()
        was_popup, self.view = self.view == "popup", view
        full, popup = view == "full", view == "popup"
        self.side_left.setVisible(full or popup)
        self.middle.setDirection(QBoxLayout.Direction.BottomToTop if popup else QBoxLayout.Direction.LeftToRight)
        self.middle.setStretch(1, 0 if popup else 7)
        self._spread_command((1, 3, 1) if full else (0, 1, 0))
        self.clock.setVisible(not popup)
        self.net.setVisible(not popup)
        self.gear_button.setVisible(not popup)
        self.toggles.setVisible(not popup)
        self.picture_button.setVisible(not popup)
        scale = min(self.app.settings.current.ui.text_scale, 150) / 100
        self.reactor.setMaximumHeight(round(170 * scale) if popup else 16_777_215)
        set_icon(self.compact_button, "compact" if full else "expand")
        tip = "Switch to the compact window" if full else "Open the full window"
        self.compact_button.setToolTip(tip)
        self.compact_button.setAccessibleName(tip)
        tip = "Close the popup and wait for “Hey, ULTRON”" if popup else "Shut down safely"
        self.close_button.setToolTip(tip)
        self.close_button.setAccessibleName(tip)
        self._set_on_top(popup or self.app.settings.current.ui.always_on_top)
        self.setMinimumSize(0, 0)
        self._fit()
        self.resize(self._full_size if full else QSize(560, 640) if view == "compact" else QSize(round(440 * scale), round(700 * scale)))
        screen = self.screen().availableGeometry()
        if popup:
            self.move(screen.right() - self.width() - 18, screen.bottom() - self.height() - 18)
        elif was_popup:
            self.move(screen.center() - self.rect().center())
        QTimer.singleShot(0, self, self._fit)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        """Hides the readings when there is no room for them, and never lets the window become too small for its text."""
        self.unlock_button.setVisible(self.view == "popup" and self.app._locked())
        sides = self.side_left.minimumWidth() + self.centre.minimumSizeHint().width() + 52
        room = self.view == "full" and self.width() >= sides + self.side_right.minimumWidth() + 12
        if self.side_right.isVisibleTo(self) != room:
            self.side_right.setVisible(room)
        parts = (self.header, self.centre, self.footer)
        if self.view == "full":
            wide, high = max(900, sides + 2), max(600, sum(p.minimumSizeHint().height() for p in parts) + 8)
        elif self.view == "compact":
            wide = max(540, self.centre.minimumSizeHint().width() + 42, self.header.minimumSizeHint().width() + 2)
            high = max(560, sum(p.minimumSizeHint().height() for p in parts) + 8)
        else:
            wide, high = max(380, self.header.minimumSizeHint().width() + 2), 440
        screen = self.screen().availableGeometry().size()
        smallest = QSize(min(wide, screen.width()), min(high, screen.height()))
        if self.minimumSize() != smallest:
            self.setMinimumSize(smallest)

    def paintEvent(self, event: QPaintEvent) -> None:
        """The background: nearly black, with the light of the core behind it and a faint grid."""
        side = min(self.reactor.width(), self.reactor.height()) if self.reactor.isVisible() else 0
        middle = self.reactor.mapTo(self, self.reactor.rect().center())
        key = (self.size(), side, middle, self.devicePixelRatioF(), theme.current)
        if self._backdrop is None or self._backdrop_key != key:
            self._backdrop, self._backdrop_key = self._draw_backdrop(side, QPointF(middle)), key
        painter = QPainter(self)
        painter.setClipRegion(event.region())
        painter.drawPixmap(0, 0, self._backdrop)
        painter.end()

    def _draw_backdrop(self, side: int, middle: QPointF) -> QPixmap:
        t, ratio = theme.current, self.devicePixelRatioF()
        pixmap = QPixmap(round(self.width() * ratio), round(self.height() * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(QColor(t.back))
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        whole = QRectF(self.rect())
        if side > 0:
            reach = side * 1.05
            light = QRadialGradient(middle, reach)
            for stop, alpha in ((0, 0.85), (0.35, 0.60), (0.62, 0.22), (1, 0)):
                ink = QColor(t.glow)
                ink.setAlphaF(alpha)
                light.setColorAt(stop, ink)
            p.fillRect(whole, light)
        if t.grid and side > 0:
            reach, step = side * 0.80, side / 8
            for index in range(-7, 8):
                far = abs(index) * step
                if far >= reach:
                    continue
                half = (reach**2 - far**2) ** 0.5
                for vertical in (True, False):
                    one = middle + (QPointF(index * step, -half) if vertical else QPointF(-half, index * step))
                    two = middle + (QPointF(index * step, half) if vertical else QPointF(half, index * step))
                    line = QLinearGradient(one, two)
                    for stop, alpha in ((0, 0), (0.5, 0.16), (1, 0)):
                        colour = QColor(t.bright)
                        colour.setAlphaF(alpha)
                        line.setColorAt(stop, colour)
                    p.setPen(QPen(line, 1))
                    p.drawLine(one, two)
        p.setPen(QPen(QColor(t.line), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(whole.adjusted(0.5, 0.5, -0.5, -0.5))
        p.end()
        return pixmap

    def _edges(self, point: QPoint) -> Qt.Edge:
        edges = Qt.Edge(0)
        if point.x() < EDGE:
            edges |= Qt.Edge.LeftEdge
        elif point.x() > self.width() - EDGE:
            edges |= Qt.Edge.RightEdge
        if point.y() < EDGE:
            edges |= Qt.Edge.TopEdge
        elif point.y() > self.height() - EDGE:
            edges |= Qt.Edge.BottomEdge
        return edges

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if isinstance(event, QMouseEvent) and isinstance(watched, QWidget):
            self.app.touch()
            edges = self._edges(watched.mapTo(self, event.position().toPoint()))
            handle = self.windowHandle()
            if event.type() == QEvent.Type.MouseMove and not event.buttons():
                shape = Qt.CursorShape.ArrowCursor
                if edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
                    shape = Qt.CursorShape.SizeHorCursor
                elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
                    shape = Qt.CursorShape.SizeVerCursor
                elif edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
                    shape = Qt.CursorShape.SizeFDiagCursor
                elif edges:
                    shape = Qt.CursorShape.SizeBDiagCursor
                watched.setCursor(shape)
            elif event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton and handle is not None:
                if edges:
                    handle.startSystemResize(edges)
                    return True
                if watched is self.header:
                    handle.startSystemMove()
                    return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        self.app.touch()
        super().keyPressEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.closing:
            event.accept()
            return
        self.closing = True
        self.timer.stop()
        self.cancel.cancel()
        Job.stop_all()
        self.idle_bar.hide()
        self.tray.show_state("off", False)
        size = self.size() if self.view == "full" else self._full_size
        try:
            self.app.settings.update(lambda s: _keep_size(s, size))
        except UltronError, ValueError:
            log.warning("window size was not saved")
        self.hide()
        failed = self.app.close()
        if failed:
            log.warning("stop steps that failed: %s", failed)
        event.accept()
        QApplication.quit()


def _keep_size(settings: Settings, size: QSize) -> None:
    settings.ui.width, settings.ui.height = max(900, min(size.width(), 4000)), max(600, min(size.height(), 3000))


def windows_reduces_motion() -> bool:
    """Follows the Windows setting 'Show animations in Windows'."""
    if sys.platform != "win32":
        return False
    import ctypes

    value = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0)
    return not value.value


def network_connected() -> bool | None:
    """Asks Windows whether a network is connected. Nothing is sent, in any mode."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    try:
        flags = wintypes.DWORD()
        return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(flags), 0))
    except AttributeError, OSError:
        return None
