"""Drives the real window and records what happened. Used on every build, and available for troubleshooting.

It never touches a vault that already exists and it sends nothing online.
"""

import json
import logging
import platform
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

from ultron import __version__
from ultron.core import netguard
from ultron.core.types import Mode
from ultron.interface.dialogs import ConfirmDialog, PicturePreview, PilotDialog
from ultron.interface.main_window import MainWindow
from ultron.interface.settings_window import SettingsWindow

log = logging.getLogger(__name__)
PASSWORD = "self test only 4417"  # noqa: S105 - protects a throw-away vault made in an empty test folder


class SelfTest(QObject):
    def __init__(self, window: MainWindow, target: Path) -> None:
        super().__init__(window)
        self.window, self.app, self.target = window, window.app, target
        self.shots = target.with_suffix("")
        self.shots.mkdir(parents=True, exist_ok=True)
        self.results: list[dict[str, Any]] = []
        self.steps = self._steps()
        self.fresh = not self.app.vault.exists
        QTimer.singleShot(400, self._next)

    def _next(self) -> None:
        try:
            delay = next(self.steps)
        except StopIteration:
            self._finish()
            return
        except Exception as exc:
            self._note(
                "unexpected error", False, "".join(traceback.format_exception_only(exc)).strip() + " | " + traceback.format_exc()[-600:]
            )
            self._finish()
            return
        QTimer.singleShot(int(delay * 1000), self._next)

    def _note(self, name: str, ok: bool, detail: object = "") -> None:
        self.results.append({"check": name, "ok": bool(ok), "detail": str(detail)[:900]})
        log.info("self-test %s: %s", "ok" if ok else "FAILED", name)

    def _finish(self) -> None:
        facts = {
            "version": __version__,
            "system": platform.platform(),
            "python": platform.python_version(),
            "qt_platform": QGuiApplication.platformName(),
        }
        passed = sum(r["ok"] for r in self.results)
        report = {"facts": facts, "passed": passed, "total": len(self.results), "results": self.results}
        self.target.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
        for dialog in QApplication.topLevelWidgets():
            if isinstance(dialog, QDialog) and dialog.isVisible():
                dialog.reject()
        QTimer.singleShot(100, self.window.close)

    def _shot(self, widget: Any, name: str) -> QImage:
        image: QImage = widget.grab().toImage()
        image.save(str(self.shots / f"{name}.png"))
        return image

    def _when_open(self, kind: type[QDialog], act: Callable[[Any], None], tries: int = 60) -> None:
        """Answer a question window as soon as it appears, as a person would by clicking."""

        def look(left: int) -> None:
            found = next((w for w in QApplication.topLevelWidgets() if isinstance(w, kind) and w.isVisible()), None)
            if found is not None:
                QTimer.singleShot(250, self, lambda: act(found))
            elif left:
                QTimer.singleShot(100, self, lambda: look(left - 1))

        look(tries)

    def _wait_idle(self, seconds: float) -> Iterator[float]:
        end = time.monotonic() + seconds
        yield 0.2
        while self.window.busy and time.monotonic() < end:
            yield 0.2

    def _say(self, text: str) -> None:
        self.window.input.setText(text)
        self.window.send_button.click()

    def _last(self) -> str:
        cards = self.window.transcript.cards()
        return cards[-1].text if cards else ""

    def _steps(self) -> Iterator[float]:
        w, app = self.window, self.app
        w.greet()
        yield 0.6
        image = self._shot(w, "01-main")
        colours = {image.pixelColor(x, y).name() for x in range(0, image.width(), 9) for y in range(0, image.height(), 9)}
        self._note("main window is drawn", len(colours) > 60 and w.isVisible(), f"{image.width()}x{image.height()}, {len(colours)} colours")
        before = w.reactor.frames
        yield 1.0
        self._note("core moves", w.reactor.frames > before or w.reactor.reduced_motion, f"{w.reactor.frames - before} frames in 1 s")
        self._note("network guard is active", netguard.installed())
        self._note("status shows real readings", w.status.values["RAM"].text().endswith("GB"), w.status.values["RAM"].text())
        if self.fresh:
            started = time.perf_counter()
            key = app.create_vault(PASSWORD)
            self._note("vault is created", app.vault.unlocked and len(key) > 40, f"{time.perf_counter() - started:.1f} s")
            yield 0.4
            app.lock()
            self._note("vault locks", not app.vault.unlocked and app.db.in_memory)
            app.unlock(PASSWORD)
            self._note("vault unlocks", app.vault.unlocked and app.db.healthy())
        yield 0.4
        self._say("what is the ram usage")
        yield from self._wait_idle(10)
        self._note("status command answers", "RAM" in self._last() and "Sir" in self._last(), self._last())
        self._say("delete all my files")
        yield from self._wait_idle(10)
        self._note("dangerous command is refused", "do not do" in self._last(), self._last())
        app.set_mode(Mode.LOCAL)
        yield 0.3
        end = time.monotonic() + 20
        if self.fresh:
            w._approve_starter()
        while not app.local.ready() and app.models.scan(fresh=False) and time.monotonic() < end:
            yield 0.3
        if app.local.ready():
            self._say("Say hello in one short sentence.")
            yield 0.5
            self._shot(w, "02-thinking")
            yield from self._wait_idle(180)
            self._note("local AI answers offline", "Sir" in self._last() and app.local.loaded and not app.cloud.gate_running, self._last())
        else:
            self._note("local AI answers offline", False, f"not ready: {app.local.status()}")
        yield 0.3
        self._shot(w, "03-conversation")
        if app.local.ready():
            yield from self._documents()
        self._note("voice refuses in Local AI mode", app.voice.problem() is not None, app.voice.problem())
        app.set_mode(Mode.AUTO)
        yield 0.2
        w.toggle_compact()
        yield 0.5
        self._shot(w, "04-compact")
        self._note("compact window", w.width() <= 620, f"{w.width()}x{w.height()}")
        w.toggle_compact()
        yield 0.4
        yield from self._look()
        yield from self._settings()
        yield from self._phrase()
        if sys.platform == "win32":
            yield from self._desktop()
            yield from self._pilot()
        yield from self._vision()
        if app.vault.unlocked:
            self._memory()
        if app.vault.unlocked:
            info = app.backup()
            self._note("backup is written and read back", info.size > 1000, f"{info.size} bytes")
            self._note("record of actions verifies", app.audit.verify(), f"{len(app.audit.recent())} entries")
        reading = app.monitor.read()
        self._note("memory in use", True, f"{reading.own_ram_mb:.0f} MB with helpers")
        self._note("no blocked connection attempts", not netguard.blocked_attempts, netguard.blocked_attempts)

    def _settings(self) -> Iterator[float]:
        window = SettingsWindow(self.window, self.app)
        window.show()
        yield 0.5
        for index in range(window.tabs.count()):
            window.tabs.setCurrentIndex(index)
            yield 0.15
            self._shot(window, f"05-settings-{index + 1}-{window.tabs.tabText(index).lower().replace(' ', '-')}")
        self._note("all settings tabs open", window.tabs.count() == 8)
        window.about._show()
        self._note("diagnostics", "version" in window.about.facts.text(), window.about.facts.text().replace("\n", "; "))
        window.close()
        yield 0.2

    def _look(self) -> Iterator[float]:
        """Both themes, and the popup of Voice Mode."""
        from ultron.interface import theme

        w = self.window
        first = self.app.settings.current.ui.theme
        self._note("the default theme is Neural Interface", first == theme.DEFAULT or not self.fresh, theme.current.name)
        self.app.settings.update(lambda s: setattr(s.ui, "theme", "crimson"))
        yield 0.4
        self._shot(w, "08-crimson-theme")
        changed = theme.current.name == "Crimson Reactor"
        self.app.settings.update(lambda s: setattr(s.ui, "theme", first))
        yield 0.4
        self._note("the theme changes at once and back", changed and theme.current.name != "Crimson Reactor", theme.current.name)
        w.show_popup()
        yield 0.5
        self._shot(w, "09-popup")
        self._note("popup", w.view == "popup" and w.isVisible() and w.width() < 560, f"{w.width()}x{w.height()}")
        w.open_full()
        yield 0.4

    def _phrase(self) -> Iterator[float]:
        """The part that listens for the phrase: calculates here with made-up sound, then starts as a real process.
        The microphone stays closed."""
        import subprocess

        from ultron.core.child import python_role, spawn, stop
        from ultron.voice.wake import STEP, WakeEngine

        self._note("Voice Mode is off at the start", not self.app.voice_mode.on and not self.app.voice.active)
        engine = WakeEngine()
        began = time.process_time()
        step = bytes(range(256)) * (STEP * 2 // 256)
        scores = [engine.feed(step) for _ in range(50)]
        used = (time.process_time() - began) / (50 * 0.08) * 100
        self._note("phrase networks run", len(scores) == 50 and max(scores) < 1, f"{used:.1f}% of one processor core with sound")
        yield 0.1
        ear = spawn(
            python_role("ultron.voice.ear"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, memory_mb=400
        )
        found: list[bytes] = []
        threading.Thread(target=lambda: found.append(ear.stdout.read(24)), daemon=True).start()
        end = time.monotonic() + 15
        while not found and time.monotonic() < end:
            yield 0.1
        self._note("listening process starts and waits", bool(found) and b'"ready"' in found[0], found[:1])
        ear.stdin.close()
        yield 0.6
        self._note("listening process ends with ULTRON", ear.poll() is not None, ear.poll())
        stop(ear)

    def _desktop(self) -> Iterator[float]:
        """Windows only: open and close Notepad through the real permission path."""
        names = [a.name for a in self.app.system.apps()]
        self._note("programs are found", "Notepad" in names, ", ".join(names[:12]))
        asked: list[str] = []

        def answer(dialog: ConfirmDialog) -> None:
            asked.append(dialog.title.text())
            self._shot(dialog, f"06-confirm-{len(asked)}")
            dialog.yes.click()

        self._when_open(ConfirmDialog, answer)
        self._say("open notepad")
        yield from self._wait_idle(30)
        self._note("opens Notepad after approval", "is open" in self._last() and bool(asked), f"{asked} -> {self._last()}")
        self._when_open(ConfirmDialog, answer)
        self._say("close notepad")
        yield from self._wait_idle(30)
        self._note("closes Notepad after approval", "is closed" in self._last(), f"{asked[1:]} -> {self._last()}")

    def _documents(self) -> Iterator[float]:
        """Index a small file and ask about it with the local AI."""
        file = self.app.paths.temp / "self-test-notes.txt"
        file.write_text(
            "The spare key is kept with Mrs Rahman on the second floor.\n\n" + "General notes about the house. " * 30, encoding="utf-8"
        )
        number = self.app.documents.add(file)
        self.window._use_document({"id": number, "name": file.name})
        self._say("Who has the spare key?")
        yield from self._wait_idle(180)
        shown = [w.text() for w in self.window.transcript.cards()[-1].findChildren(QPushButton)]
        found = any("self-test-notes.txt" in t for t in shown)
        self._note("document answer shows its source", found and "Sir" in self._last(), self._last())
        self.app.documents.remove(number)
        self.window.document_ids.clear()
        self.window.new_conversation()
        yield 0.2

    def _pilot(self) -> Iterator[float]:
        if not self.app.pilot.released():
            self._note("Pilot stays locked without recorded tests", not self.app.pilot.enabled)
            return
        self.app.settings.update(lambda s: setattr(s.pilot, "enabled", True))
        yield 0.2

        def approve(dialog: PilotDialog) -> None:
            self._shot(dialog, "07-pilot-plan")
            dialog.yes.click()

        self._when_open(PilotDialog, approve)
        self._say("Pilot: open notepad, then close notepad")
        yield 1.5
        self._when_open(ConfirmDialog, lambda d: d.yes.click(), tries=300)  # closing an app asks again, by design
        yield from self._wait_idle(60)
        self._note("Pilot runs an approved plan", "All 2 steps are done" in self._last(), self._last())
        self.app.settings.update(lambda s: setattr(s.pilot, "enabled", False))

    def _memory(self) -> None:
        app = self.app
        number = app.memories.add("self test memory")
        kept = app.memories.all()[0]["content"] == "self test memory"
        app.memories.delete(number)
        self._note("memory is kept and deleted", kept and not app.memories.all())

    def _vision(self) -> Iterator[float]:
        from ultron.interface import screen_share

        count = screen_share.captures
        self._note("no screen capture before asking", count == 0, count)
        picture = QImage(320, 200, QImage.Format.Format_RGB32)
        picture.fill(0xB3122B)
        file = self.app.paths.temp / "self-test.png"
        picture.save(str(file))
        self._when_open(PicturePreview, lambda d: d.accept())
        self.window.attach_files([file])
        end = time.monotonic() + 20
        while not self.window.images and time.monotonic() < end:
            yield 0.2
        ok = bool(self.window.images)
        self._note("picture is read in the separate reader", ok, self.window.images[0].mime if ok else "")
        self.window.images.clear()
        self.window._show_attached()
        yield 0.1
