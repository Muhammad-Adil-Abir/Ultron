"""What the user sees in Voice Mode: a small still bar, the popup after the phrase, and clear signs of the microphone."""

import sys
import time

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from tests.integration.test_voice import SILENCE, FakeCard, sound
from tests.integration.test_voice_mode import QUESTION, FakeEar
from ultron.core.types import Mode
from ultron.interface import theme
from ultron.interface.idle import LOCKED, POWER, SESSION, UNLOCKED, SystemWatch
from ultron.interface.main_window import MainWindow
from ultron.interface.settings_window import SettingsWindow


@pytest.fixture
def talk(make_app, provider, qtbot):
    provider.reset()
    FakeEar.made = []
    app = make_app(audio=FakeCard(), listener=FakeEar)
    app.settings.update(lambda s: s.cloud.test_base_urls.update(groq=f"{provider.url}/groq"))
    app.set_cloud_key("groq", "test-key-for-groq-0123456789", True)
    app.settings.update(lambda s: (setattr(s.voice, "stt_provider", "groq"), setattr(s.voice, "tts_provider", "groq"), setattr(s.voice, "follow_up_seconds", 5)) and None)
    window = MainWindow(app)
    window.show()
    qtbot.waitExposed(window)
    yield window
    window.closing = True
    window.idle_bar.hide()
    window.timer.stop()
    window.hide()
    window.deleteLater()


def visible():
    return [w for w in QApplication.topLevelWidgets() if w.isVisible() and w.width() > 20]


def hands_free(window, qtbot):
    qtbot.mouseClick(window.voice_toggle, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(window.idle_bar.isVisible, timeout=3000)


@pytest.mark.tid("T-52", "T-54")
def test_only_a_small_still_bar_while_waiting(talk, qtbot):
    hands_free(talk, qtbot)
    bar = talk.idle_bar
    assert not talk.isVisible() and visible() == [bar] and bar.width() < 420 and bar.height() < 90
    assert not talk.reactor.animating and bar.title.text() == "Microphone on" and "Hey, ULTRON" in bar.note.text()
    before = bar.grab().toImage()
    frames = talk.reactor.frames
    QTest.qWait(1700)
    assert bar.grab().toImage() == before and talk.reactor.frames == frames, "nothing may move while waiting"
    screen = bar.screen().availableGeometry()
    assert screen.contains(bar.geometry())


@pytest.mark.tid("T-52")
def test_the_phrase_opens_the_popup_and_quiet_closes_it(talk, qtbot, provider):
    hands_free(talk, qtbot)
    FakeEar.made[-1].phrase()
    qtbot.waitUntil(talk.isVisible, timeout=2000)
    assert talk.view == "popup" and not talk.idle_bar.isVisible() and talk.width() < 500 and talk.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    qtbot.waitUntil(lambda: talk.state_text.text() == "LISTENING", timeout=2000)
    assert talk.mic_bar.isVisible() and "Microphone is on" in talk.mic_text.text() and "Groq" in talk.mic_text.text() and talk.reactor.animating
    FakeEar.made[-1].talk(QUESTION)
    qtbot.waitUntil(lambda: len(talk.transcript.cards()) >= 2, timeout=8000)
    assert "RAM" in talk.transcript.cards()[-1].text and talk.side_left.isVisible()
    qtbot.waitUntil(talk.idle_bar.isVisible, timeout=12000)
    assert not talk.isVisible() and talk.app.voice_mode.state == "idle" and not talk.reactor.animating


@pytest.mark.tid("T-54")
def test_mute_and_stop_are_one_click_away_everywhere(talk, qtbot):
    hands_free(talk, qtbot)
    bar, mode = talk.idle_bar, talk.app.voice_mode
    qtbot.mouseClick(bar.mute_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: bar.title.text() == "Microphone off", timeout=1000)
    assert mode.state == "muted" and bar.note.text() == "Muted" and "Unmute" in bar.mute_button.accessibleName()
    qtbot.mouseClick(bar.mute_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: bar.title.text() == "Microphone on", timeout=1000)
    FakeEar.made[-1].phrase()
    qtbot.waitUntil(talk.mic_bar.isVisible, timeout=2000)
    assert talk.mic_mute.isVisible() and talk.mic_stop.isVisible()
    qtbot.mouseClick(talk.mic_mute, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(bar.isVisible, timeout=2000)
    assert mode.state == "muted"
    qtbot.mouseClick(bar.stop_button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: talk.isVisible() and not bar.isVisible(), timeout=2000)
    assert mode.state == "off" and talk.view == "full" and not talk.mic_bar.isVisible() and not talk.voice_toggle.isChecked()


@pytest.mark.tid("T-53")
def test_local_mode_popup_is_for_typing(talk, qtbot, provider):
    talk.app.set_mode(Mode.LOCAL)
    hands_free(talk, qtbot)
    FakeEar.made[-1].phrase()
    qtbot.waitUntil(talk.isVisible, timeout=2000)
    assert talk.view == "popup" and "Microphone is off" in talk.mic_text.text() and talk.banner.isVisible()
    talk.input.setText("what is the ram usage")
    qtbot.keyClick(talk.input, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: len(talk.transcript.cards()) >= 2 and not talk.busy, timeout=8000)
    assert not provider.requests and talk.app.voice_mode.state == "typing"
    talk._used = time.monotonic() - 60
    talk._pulse()
    qtbot.waitUntil(talk.idle_bar.isVisible, timeout=2000)


@pytest.mark.tid("T-52")
def test_typing_in_the_popup_closes_the_microphone(talk, qtbot, provider):
    hands_free(talk, qtbot)
    FakeEar.made[-1].phrase()
    qtbot.waitUntil(talk.isVisible, timeout=2000)
    FakeEar.made[-1].talk(SILENCE * 20 + sound(1.0))
    qtbot.keyClicks(talk.input, "x")
    assert talk.app.voice_mode.state == "typing" and FakeEar.made[-1].orders[-1] == "closed"
    talk._used = time.monotonic() - 60
    talk._pulse()
    assert talk.app.voice_mode.state == "typing", "half-typed words keep the popup open"
    qtbot.wait(200)
    assert not provider.requests


@pytest.mark.tid("T-52")
def test_the_whole_window_can_stay_open_while_waiting(talk, qtbot):
    hands_free(talk, qtbot)
    qtbot.mouseClick(talk.idle_bar.open_button, Qt.MouseButton.LeftButton)
    assert talk.isVisible() and talk.view == "full" and talk.mic_bar.isVisible() and "Sound stays on this PC" in talk.mic_text.text()
    FakeEar.made[-1].phrase()
    qtbot.waitUntil(lambda: talk.state_text.text() == "LISTENING", timeout=2000)
    assert talk.view == "full", "no popup when the window is already open"
    qtbot.waitUntil(lambda: QGuiApplication.focusWindow() is talk.windowHandle(), timeout=5000)
    qtbot.keyClick(talk, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: talk.app.voice_mode.state == "idle", timeout=2000)
    assert talk.isVisible()


@pytest.mark.tid("T-55")
def test_windows_messages_for_sleep_and_locking(talk, qtbot):
    hands_free(talk, qtbot)
    watch, mode = talk.watch, talk.app.voice_mode
    watch.handle(POWER, 0x4)
    assert mode.state == "paused"
    watch.handle(POWER, 0x12)
    watch.handle(POWER, 0x7)
    assert mode.state == "idle"
    watch.handle(SESSION, LOCKED)
    assert mode.state == "paused" and not mode.microphone
    watch.handle(SESSION, UNLOCKED)
    assert mode.state == "idle"
    watch.handle(POWER, 0xA)  # battery level changed: not our business
    assert mode.state == "idle"
    assert SystemWatch(lambda *_: None).nativeEventFilter(b"xcb_generic_event_t", 0) == (False, 0)


@pytest.mark.tid("T-55")
@pytest.mark.skipif(sys.platform != "win32", reason="real Windows messages")
def test_real_windows_messages_reach_voice_mode(talk, qtbot):
    """Windows sends these to every window when the PC sleeps or is locked. Here they are sent by hand to the hidden windows."""
    import ctypes

    hands_free(talk, qtbot)
    send, mode = ctypes.windll.user32.SendMessageW, talk.app.voice_mode
    handle = ctypes.c_void_p(int(talk.idle_bar.winId()))
    for message, down, up in ((POWER, 0x4, 0x12), (SESSION, LOCKED, UNLOCKED)):
        send(handle, message, down, 0)
        qtbot.waitUntil(lambda: mode.state == "paused", timeout=2000)
        assert not mode.microphone and FakeEar.made[-1].orders[-1] == "closed"
        send(handle, message, up, 0)
        qtbot.waitUntil(lambda: mode.state == "idle", timeout=2000)


@pytest.mark.tid("T-57")
def test_trying_the_phrase_in_settings(talk, qtbot):
    settings = SettingsWindow(talk, talk.app, "Voice")
    settings.show()
    page = settings.voice
    qtbot.mouseClick(page.test_button, Qt.MouseButton.LeftButton)
    assert talk.app.voice_mode.state == "testing" and talk.isVisible() and not talk.idle_bar.isVisible()
    ear = FakeEar.made[-1]
    ear.say("L", {"score": 0.4, "loud": 0.2, "heard": False})
    ear.say("L", {"score": 0.93, "loud": 0.3, "heard": True})
    qtbot.waitUntil(lambda: "once" in page.test_text.text(), timeout=1000)
    assert page.test_level.value() == 93 and "Microphone is on" in page.test_text.text()
    settings.reject()
    assert talk.app.voice_mode.state == "off" and ear.closed == 1


@pytest.mark.tid("T-59")
def test_themes_change_at_once_and_bad_files_are_refused(talk, qtbot):
    folder = talk.app.paths.themes
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ocean.json").write_text('{"name": "Ocean", "based_on": "neural", "bright": "#35B6FF", "accent": "#0B5A8C", "accent_text": "#6CC8FF", "corner": "#7AD0FF"}')
    (folder / "grey-on-grey.json").write_text('{"text": "#555555"}')
    (folder / "script.json").write_text('{"text_fonts": ["x; } * { background: url(http://evil.example)"]}')
    (folder / "neural.json").write_text('{"name": "Not me"}')
    themes, refused = theme.find(folder)
    assert set(themes) == {"neural", "crimson", "ocean"} and refused == ["grey-on-grey.json", "neural.json", "script.json"]
    settings = SettingsWindow(talk, talk.app)
    box = settings.general.theme
    assert [box.itemText(i) for i in range(box.count())] == ["Neural Interface", "Crimson Reactor", "Ocean"] and box.currentData() == "neural"
    seen = set()
    for key in ("crimson", "ocean", "neural"):
        box.setCurrentIndex(box.findData(key))
        qtbot.wait(80)
        assert theme.current == themes[key] and talk.app.settings.current.ui.theme == key
        image = talk.now.title.grab().toImage()  # a still part with coloured text
        seen.add(tuple(image.pixelColor(x, y).rgb() for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)))
    assert len(seen) == 3
    settings.close()
    talk.app.settings.update(lambda s: setattr(s.ui, "theme", "gone"))
    qtbot.wait(50)
    assert theme.current == themes["neural"], "a theme file that is gone falls back to the default"


def test_a_question_window_keeps_the_big_window_open(talk, qtbot):
    dialog = QDialog(talk)
    dialog.show()
    talk.app.voice_mode.start()
    qtbot.wait(100)
    assert talk.isVisible() and talk.mic_bar.isVisible()
    dialog.close()
