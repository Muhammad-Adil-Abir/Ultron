import re
import sys
import time

import psutil
import pytest
from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from tests.conftest import PASSWORD
from ultron.core.types import CancelToken, ImagePart, Message, Mode, Privacy
from ultron.desktop_control.actions import Level, OpenApp
from ultron.desktop_control.pilot import Plan
from ultron.desktop_control.pipeline import ConfirmRequest
from ultron.desktop_control.targets import Target
from ultron.interface import screen_share, theme
from ultron.interface.dialogs import ConfirmDialog, ConsentDialog, CreateVaultDialog, PicturePreview, PilotDialog, UnlockDialog
from ultron.interface.managers import AuditViewer, DocumentManager, HistoryManager, MemoryManager, PermissionManager, WorkflowManager
from ultron.interface.settings_window import SettingsWindow
from ultron.interface.widgets import MessageCard
from ultron.orchestration.assistant import ConsentRequest


def inside_scroll(widget):
    while widget is not None:
        if widget.metaObject().className() == "QScrollArea" or widget.objectName() == "qt_scrollarea_viewport":
            return True
        widget = widget.parentWidget()
    return False


def layout_problems(root):
    """Text that does not fit, controls that leave the window and controls that overlap."""
    found, boxes = [], []
    for w in root.findChildren(QWidget):
        if not w.isVisible() or w.window() is not root or w.width() == 0:
            continue
        box = QRect(w.mapTo(root, QPoint(0, 0)), w.size())
        if isinstance(w, QPushButton) and w.text():
            if w.sizePolicy().horizontalPolicy() is not QSizePolicy.Policy.Ignored and w.fontMetrics().horizontalAdvance(w.text()) > w.width():
                found.append(f"button text cut: {w.text()!r} {w.width()}")
        if isinstance(w, QLabel) and w.text() and not w.wordWrap() and w.sizeHint().width() > w.width() + 1:
            found.append(f"label cut: {w.text()!r} {w.sizeHint().width()} > {w.width()}")
        if isinstance(w, QLabel) and w.text() and w.wordWrap() and w.heightForWidth(w.width()) > w.height() + 2:
            found.append(f"label lines cut: {w.text()[:40]!r}")
        if isinstance(w, QAbstractButton | QLineEdit | QComboBox | QLabel) and not inside_scroll(w):
            if not root.rect().adjusted(-1, -1, 1, 1).contains(box):
                found.append(f"outside the window: {type(w).__name__} {getattr(w, 'text', str)()!r} {box}")
            if not isinstance(w.parentWidget(), QComboBox | QLineEdit):
                boxes.append((w, box))
    for i, (a, first) in enumerate(boxes):
        for b, second in boxes[i + 1 :]:
            if not a.isAncestorOf(b) and not b.isAncestorOf(a) and first.adjusted(1, 1, -1, -1).intersects(second.adjusted(1, 1, -1, -1)):
                found.append(f"overlap: {getattr(a, 'text', str)()!r} and {getattr(b, 'text', str)()!r}")
    return found


@pytest.mark.tid("T-59")
def test_the_default_look_follows_the_reference(window, app, qtbot):
    """The parts and words that the user's picture shows, and its colours: nearly black, with orange-red headings."""
    look = theme.current
    assert app.settings.current.ui.theme == "neural" and look.core == "particles" and look.corners and look.capitals
    assert [w.text() for w in (window.brand, window.talk.title, window.system.title, window.now.title, window.state_text)] == ["U·L·T·R·O·N", "TRANSCRIPT", "SYSTEM", "NOW", "STANDBY"]
    assert [b.text().strip() for b in (window.voice_toggle, window.vision_toggle, window.pilot_toggle)] == ["HANDS-FREE", "VISION MODE", "PILOT MODE"]
    assert window.mode_button.text().startswith("NEURAL INTERFACE · ") and window.input.placeholderText() == "Type a command…"
    assert re.fullmatch(r"\d\d:\d\d [AP]M", window.time_text.text()) and re.fullmatch(r"[A-Z]{3}, [A-Z]{3} \d+", window.date_text.text())
    assert [n.text() for n in window.status.names.values()][:7] == ["CPU", "RAM", "MODEL", "SPEED", "EARS", "VOICE", "UPTIME"]
    window.resize(1200, 780)
    qtbot.wait(100)
    left, core, right = (w.mapTo(window, QPoint(0, 0)).x() for w in (window.talk, window.reactor, window.system))
    assert left < core < right and window.command_bar.mapTo(window, QPoint(0, 0)).y() > window.toggles.mapTo(window, QPoint(0, 0)).y()
    image = window.grab().toImage()
    corner, middle = image.pixelColor(8, image.height() - 8), image.pixelColor(window.reactor.mapTo(window, window.reactor.rect().center()))
    assert corner.lightness() < 25 and middle.red() > 90 and middle.red() > 1.5 * middle.blue()


@pytest.mark.tid("T-59")
def test_the_speed_of_the_last_answer_is_shown(window, app, provider, qtbot):
    provider.reset()
    provider.script, provider.answer = ["slow"], "word " * 12
    app.settings.update(lambda s: s.cloud.test_base_urls.update(groq=f"{provider.url}/groq"))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    assert window.status.values["Speed"].text() == "No answer yet"
    window.input.setText("Explain tea")
    window.send()
    qtbot.waitUntil(lambda: not window.busy, timeout=15000)
    assert re.fullmatch(r"[\d.]+ tokens/sec", window.status.values["Speed"].text()), window.status.values["Speed"].text()


@pytest.mark.tid("T-09", "T-59")
@pytest.mark.parametrize("scale", [100, 150, 200])
@pytest.mark.parametrize("size", [(900, 600), (1200, 780), (1600, 1000), "compact", "popup"])
@pytest.mark.parametrize("look", ["neural", "crimson"])
def test_nothing_is_cut_off(window, app, qtbot, size, scale, look):
    app.settings.update(lambda s: (setattr(s.ui, "text_scale", scale), setattr(s.ui, "theme", look)) and None)
    qtbot.wait(50)
    window.greet()
    window.transcript.add(MessageCard("user", "Sir, 10:00", "Explain this, please. " * 6))
    if size in ("compact", "popup"):
        window._set_view(size)
    else:
        window.resize(*size)
    qtbot.wait(120)
    assert not layout_problems(window)


def requests():
    target = Target("file", "C:/Users/Someone/Downloads/a very long folder name/setup file for the printer.exe", "setup file for the printer.exe", "k", True)
    sensitive = ConfirmRequest("Open setup file for the printer.exe, Sir? This needs care.", "Open", target, Level.SENSITIVE, "No. It could change this PC.", "I ask every time.", False,
                               (("File", target.value), ("Publisher", "Not signed by any publisher"), ("Warning", "This kind of file can run code on this PC.")))
    normal = ConfirmRequest("Open Notepad, Sir?", "Open", Target("app", "C:/Windows/notepad.exe", "Notepad", "k"), Level.NEW, "Yes.", "This is the first time.", True)
    return sensitive, normal


def every_dialog(window, app):
    sensitive, normal = requests()
    plan = Plan("Pilot plan", (OpenApp(name="Notepad"), OpenApp(name="Calculator")))
    consent = ConsentRequest("Groq", "model", (Message("system", "rules"), Message("user", "My private words " * 40, Privacy.PRIVATE)), 0.0, True, "They keep data for 30 days.")
    picture = ImagePart("image/png", png_bytes(), "Shared", 320, 200)
    return [ConfirmDialog(window, sensitive), ConfirmDialog(window, normal), PilotDialog(window, plan, 10, 120), ConsentDialog(window, consent),
            PicturePreview(window, picture, retake=lambda: None), CreateVaultDialog(window, lambda p: ""), UnlockDialog(window, lambda p: None, lambda a, b: None),
            HistoryManager(window, app), MemoryManager(window, app), DocumentManager(window, app), PermissionManager(window, app), WorkflowManager(window, app), AuditViewer(window, app)]


def png_bytes():
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QImage

    image = QImage(320, 200, QImage.Format.Format_RGB32)
    image.fill(0x336699)
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


@pytest.mark.tid("T-09")
@pytest.mark.parametrize("scale", [100, 150, 200])
def test_question_windows_fit(window, app, qtbot, scale):
    app.settings.update(lambda s: setattr(s.ui, "text_scale", scale))
    qtbot.wait(50)
    for dialog in every_dialog(window, app):
        dialog.show()
        qtbot.wait(60)
        problems = layout_problems(dialog)
        dialog.close()
        assert not problems, (type(dialog).__name__, problems)


@pytest.mark.tid("T-09")
@pytest.mark.parametrize("scale", [100, 200])
def test_settings_fit(window, app, qtbot, scale):
    app.settings.update(lambda s: setattr(s.ui, "text_scale", scale))
    qtbot.wait(50)
    settings = SettingsWindow(window, app)
    settings.show()
    for index in range(settings.tabs.count()):
        settings.tabs.setCurrentIndex(index)
        qtbot.wait(60)
        assert not layout_problems(settings), settings.tabs.tabText(index)
    settings.close()


@pytest.mark.tid("T-10")
def test_window_stays_quick_while_the_ai_is_busy(window, app, provider, qtbot):
    provider.reset()
    provider.answer = "A sentence with **bold** words and `code` in it. " * 200
    app.settings.update(lambda s: s.cloud.test_base_urls.update(groq=f"{provider.url}/groq"))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    gaps, last = [], [time.perf_counter()]

    def beat():
        now = time.perf_counter()
        gaps.append(now - last[0])
        last[0] = now

    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    timer.timeout.connect(beat)
    timer.start(5)
    window.input.setText("Explain tea")
    qtbot.mouseClick(window.send_button, Qt.MouseButton.LeftButton)
    assert window.busy
    qtbot.keyClicks(window.input, "typing while it answers")
    qtbot.waitUntil(lambda: not window.busy, timeout=30000)
    timer.stop()
    assert window.input.text() == "typing while it answers"
    worst = max(gaps[1:]) * 1000
    print(f"longest pause: {worst:.0f} ms over {len(gaps)} beats")
    assert worst < 100
    assert "Sir" in window.transcript.cards()[-1].text


@pytest.mark.tid("T-10", "T-23")
def test_stop_button(window, app, provider, qtbot):
    provider.reset()
    provider.script, provider.answer = ["slow"], "word " * 200
    app.settings.update(lambda s: s.cloud.test_base_urls.update(groq=f"{provider.url}/groq"))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    window.input.setText("Explain tea")
    qtbot.keyClick(window.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: window.live is not None, timeout=8000)
    assert window.stop_button.isVisible()
    started = time.perf_counter()
    qtbot.keyClick(window, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: not window.busy, timeout=3000)
    assert time.perf_counter() - started < 1.0 and window.transcript.cards()[-1].text == "Stopped, Sir."


@pytest.mark.tid("T-11")
def test_reduced_motion(window, app, qtbot):
    window.timer.stop()  # new readings may still change the picture; this test is about movement
    app.settings.update(lambda s: setattr(s.ui, "reduced_motion", "on"))
    qtbot.wait(100)
    for state in ("ready", "listening", "thinking", "acting", "approval", "speaking", "offline"):
        window.reactor.set_state(state)
        qtbot.wait(60)
        before = window.reactor.grab().toImage()
        assert not window.reactor.animating
        qtbot.wait(120)
        assert window.reactor.grab().toImage() == before, state
    window.reactor.set_state("ready")
    app.settings.update(lambda s: setattr(s.ui, "reduced_motion", "off"))
    qtbot.wait(100)
    assert window.reactor.animating


@pytest.mark.tid("T-12")
@pytest.mark.parametrize("pair", [(k, *p) for k, t in theme.find()[0].items() for p in t.text_pairs()], ids=lambda p: f"{p[0]}: {p[1]}")
def test_contrast(pair):
    assert theme.contrast(pair[2], pair[3]) >= 4.5


@pytest.mark.tid("T-12")
def test_keyboard_reaches_everything(window, app, qtbot):
    settings = SettingsWindow(window, app)
    for root in (window, settings, *every_dialog(window, app)):
        root.show()
        qtbot.wait(40)
        for w in root.findChildren(QWidget):
            if w.window() is root and w.isVisible() and w.isEnabled() and isinstance(w, QPushButton | QCheckBox | QLineEdit | QComboBox) and not w.objectName().startswith("qt_"):
                assert w.focusPolicy() & Qt.FocusPolicy.TabFocus, f"{type(root).__name__}: {w}"
                name = w.accessibleName() or getattr(w, "text", str)() or w.toolTip() or getattr(w, "placeholderText", str)()
                assert name, f"{type(root).__name__}: a control has no name for screen readers: {w}"
        if root is not window:
            root.close()
    seen, w = set(), window.input
    while w not in seen:
        seen.add(w)
        w = w.nextInFocusChain()
    for control in (window.send_button, window.voice_toggle, window.vision_toggle, window.pilot_toggle, window.mode_button, window.menu_button, window.gear_button, window.compact_button,
                    window.close_button, window.mic_button, window.picture_button, window.talk.fold, window.system.fold, window.now.fold):
        assert control in seen
    names = [a.text().split("\t")[0] for m in (window.menu, window.modes, window.attach_menu) for a in m.actions() if a.text()]
    assert {"New conversation", "Conversations", "Memory", "Documents", "Permissions", "Lock the vault", "Settings", "Minimise", "Shut down safely",
            "Local AI", "Cloud AI", "Automatic", "Attach a file or picture", "Share an area of the screen", "Ask my documents"} <= set(names)


@pytest.mark.tid("T-13")
def test_status_panel_is_true(window, app, qtbot):
    window.timer.stop()
    window._pulse()
    value = window.status.values
    assert abs(float(re.match(r"[\d.]+", value["RAM"].text())[0]) - (psutil.virtual_memory().total - psutil.virtual_memory().available) / 1024**3) < 0.4
    qtbot.wait(600)
    window._pulse()  # from here, both measure the same two seconds
    before = psutil.cpu_times()
    qtbot.wait(2000)
    after = psutil.cpu_times()
    window._pulse()
    whole, idle = sum(after[:4]) - sum(before[:4]), after.idle - before.idle
    if sys.platform == "win32":
        whole = (after.user + after.system + after.idle) - (before.user + before.system + before.idle)
    mine = 100 * (1 - idle / whole)
    shown = float(value["CPU"].text().rstrip("%"))
    assert abs(shown - mine) <= 5, (shown, mine)
    window._pulse()
    assert float(value["CPU"].text().rstrip("%")) == shown, "a second reading at once must not be chance"
    assert value["Vault"].text().startswith("Locks in") and value["Ears"].text() == "Off" and value["Model"].text() == "Auto / No local model"
    app.set_mode(Mode.LOCAL)
    qtbot.wait(20)
    window._pulse()
    assert value["Provider"].text() == "Off in Local AI" and window.mode_actions["local"].isChecked() and "LOCAL AI" in window.mode_button.text()
    app.lock()
    qtbot.wait(20)
    window._pulse()
    assert value["Vault"].text() == "Locked"


@pytest.mark.tid("T-36")
def test_enter_never_approves_a_sensitive_action(window, qtbot):
    sensitive, normal = requests()
    dialog = ConfirmDialog(window, sensitive)
    dialog.show()
    qtbot.waitExposed(dialog)
    assert dialog.no.hasFocus() or dialog.focusWidget() is dialog.no
    qtbot.keyClick(dialog, Qt.Key.Key_Return)
    assert dialog.result() == QDialog.DialogCode.Rejected and not dialog.reply().allow and not dialog.remember.isVisible()
    dialog = ConfirmDialog(window, normal)
    dialog.show()
    dialog.remember.setChecked(True)
    qtbot.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.reply().allow and not dialog.reply().remember
    dialog = ConfirmDialog(window, normal)
    dialog.show()
    dialog.remember.setChecked(True)
    qtbot.mouseClick(dialog.yes, Qt.MouseButton.LeftButton)
    assert dialog.reply().allow and dialog.reply().remember


def answer_when_open(kind, act, tries=100):
    def look(left):
        found = next((w for w in QApplication.topLevelWidgets() if isinstance(w, kind) and w.isVisible()), None)
        if found is not None:
            act(found)
        elif left:
            QTimer.singleShot(30, lambda: look(left - 1))

    look(tries)


@pytest.mark.tid("T-36", "T-29")
def test_typed_command_asks_on_screen(window, app, desktop, qtbot):
    answer_when_open(ConfirmDialog, lambda d: qtbot.mouseClick(d.no, Qt.MouseButton.LeftButton))
    window.input.setText("open notepad")
    qtbot.keyClick(window.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not window.busy, timeout=8000)
    assert not desktop.calls and window.transcript.cards()[-1].text.startswith("Understood, Sir")
    answer_when_open(ConfirmDialog, lambda d: qtbot.mouseClick(d.yes, Qt.MouseButton.LeftButton))
    window.input.setText("open notepad")
    qtbot.keyClick(window.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not window.busy, timeout=8000)
    assert desktop.calls and window.transcript.cards()[-1].text == "Notepad is open, Sir."


@pytest.mark.tid("T-35")
def test_no_capture_without_the_action(window, app, qtbot):
    screen_share.captures = 0
    for text in ("what is on my screen", "look at my screen", "take a screenshot"):
        window.input.setText(text)
        window.send()
        qtbot.waitUntil(lambda: not window.busy, timeout=8000)
    assert screen_share.captures == 0 and not window.images
    window.share_screen()
    picker = window.picker
    assert picker is not None and picker.isVisible() and not window.isVisible() and screen_share.captures == 0
    qtbot.keyClick(picker, Qt.Key.Key_Escape)
    qtbot.waitUntil(window.isVisible, timeout=2000)
    assert screen_share.captures == 0 and window.picker is None
    answer_when_open(PicturePreview, lambda d: d.accept())
    window.share_screen()
    picker = window.picker
    qtbot.mousePress(picker, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
    qtbot.mouseMove(picker, QPoint(220, 160))
    qtbot.mouseRelease(picker, Qt.MouseButton.LeftButton, pos=QPoint(220, 160))
    qtbot.waitUntil(lambda: bool(window.images), timeout=15000)
    assert screen_share.captures == 1 and window.attached.isVisible() and "VISION: 1" in window.vision_toggle.text()
    window.toggle_vision()
    assert not window.images and not window.attached.isVisible()


@pytest.mark.tid("T-33")
def test_microphone_sign(window, app, qtbot):
    from ultron.core.events import VoiceChanged

    assert not window.mic_bar.isVisible() and not window.voice_toggle.isChecked() and not window.mic_button.isChecked()
    app.voice.active = True
    app.bus.publish(VoiceChanged(True, "Microphone is on"))
    qtbot.waitUntil(window.mic_bar.isVisible, timeout=1000)
    assert window.mic_button.isChecked() and window.mic_stop.isVisible() and "Microphone is on" in window.mic_text.text()
    app.voice.active = False
    app.bus.publish(VoiceChanged(False, "Microphone is off"))
    qtbot.waitUntil(lambda: not window.mic_bar.isVisible(), timeout=1000)


@pytest.mark.tid("T-38")
def test_links_and_pictures_in_answers_do_nothing_by_themselves(window, desktop, qtbot):
    card = MessageCard("assistant", "ULTRON", "")
    window.transcript.add(card)
    card.link.connect(window.open_link)
    card.set_text('See [this](https://evil.example/?q=SECRET) ![x](https://evil.example/pixel.png) <img src="https://evil.example/p.png"> <script>1</script>')
    qtbot.wait(200)
    from ultron.core import netguard

    assert not desktop.calls and not netguard.blocked_attempts
    seen = []
    answer_when_open(ConfirmDialog, lambda d: (seen.append(d.request.target.value), d.reject()))
    card.link.emit("https://evil.example/?q=SECRET")
    qtbot.waitUntil(lambda: not window.busy and bool(seen), timeout=5000)
    assert seen == ["https://evil.example/?q=SECRET"] and not desktop.calls


@pytest.mark.tid("T-30")
def test_locking_clears_the_screen(window, app, qtbot):
    window.input.setText("what is the ram usage")
    window.send()
    qtbot.waitUntil(lambda: not window.busy, timeout=8000)
    window.input.setText("half typed private words")
    count = len(window.transcript.cards())
    app.lock()
    qtbot.wait(100)
    assert count >= 2 and len(window.transcript.cards()) == 1 and "ram usage" not in window.transcript.cards()[0].text
    dialog = UnlockDialog(window, app.unlock, app.unlock_with_recovery)
    dialog.show()
    dialog.password.setText("wrong password here")
    qtbot.mouseClick(dialog.go, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: dialog.go.isEnabled(), timeout=8000)
    assert not app.vault.unlocked and "did not open" in dialog.message.text()
    dialog.password.setText(PASSWORD)
    qtbot.mouseClick(dialog.go, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: app.vault.unlocked, timeout=8000)


def test_memory_card_saves_only_after_a_click(window, app, qtbot):
    window.input.setText("Remember that I prefer tea")
    window.send()
    qtbot.waitUntil(lambda: not window.busy, timeout=8000)
    assert not app.memories.all()
    remember = next(b for b in window.transcript.cards()[-1].findChildren(QPushButton) if b.text() == "Remember")
    qtbot.mouseClick(remember, Qt.MouseButton.LeftButton)
    assert app.memories.all()[0]["content"] == "I prefer tea"


@pytest.mark.tid("T-45")
def test_a_very_long_conversation_stays_small(window, qtbot):
    window.transcript.clear()
    for number in range(window.transcript.MOST + 30):
        window.transcript.add(MessageCard("assistant", "ULTRON", f"Message {number}, Sir."))
    qtbot.wait(50)
    cards = window.transcript.cards()
    assert len(cards) == window.transcript.MOST and cards[-1].text.startswith(f"Message {window.transcript.MOST + 29}") and window.transcript.earlier.isVisible()
    window.transcript.clear()
    assert not window.transcript.cards() and not window.transcript.earlier.isVisible()


def test_cancel_token_type():
    assert not CancelToken().cancelled
