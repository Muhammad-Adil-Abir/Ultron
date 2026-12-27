"""Takes the manual's pictures from the real program: real windows, real local AI answers, nothing drawn by hand.

    python tools/make_screenshots.py HOME ENGINE_FOLDER MODEL

No microphone is used: in the pictures of Voice Mode a stand-in tells the program that the phrase was heard.
HOME is a new, empty folder. The vault, memory and files in the pictures are examples made here. Nothing is sent online.
"""

import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QSize, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QPixmap  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QPushButton, QWidget  # noqa: E402

from ultron import build_info  # noqa: E402
from ultron.app import Application  # noqa: E402
from ultron.core.paths import AppPaths  # noqa: E402
from ultron.core.types import CancelToken, Mode  # noqa: E402
from ultron.interface import theme  # noqa: E402
from ultron.interface.dialogs import ConfirmDialog, ConsentDialog, CreateVaultDialog, PilotDialog  # noqa: E402
from ultron.interface.main_window import MainWindow  # noqa: E402
from ultron.interface.managers import MemoryManager  # noqa: E402
from ultron.interface.settings_window import SettingsWindow  # noqa: E402

TARGET = ROOT / "docs" / "user-manual" / "images"
LEASE = """Lease agreement for the flat at 12 River Road

The monthly rent is 1200 dollars and is due on the first day of each month.

The security deposit is 2400 dollars. It is returned within thirty days after moving out.

Quiet hours are from 10 in the evening to 7 in the morning.
"""


def shot(widget: QWidget, name: str) -> None:
    QTest.qWait(250)
    ratio = 2.0 if widget.width() < 700 else 1.4  # sharp enough for print, without huge files
    picture = QPixmap(widget.size() * ratio)
    picture.setDevicePixelRatio(ratio)
    picture.fill(QColor(theme.current.back))
    widget.render(picture)
    picture.toImage().save(str(TARGET / f"{name}.png"))


class StandIn:
    """Takes the place of the listening process, so that the pictures need no microphone and no spoken phrase."""

    running = True

    def __init__(self) -> None:
        self.say: Any = None
        self.process = self

    def start(self, on_message: Any, device: str, sensitivity: str) -> None:
        self.say = on_message
        self.say("S", {"state": "ready"})

    def order(self, what: str, **more: Any) -> None:
        self.say("S", {"state": "closed" if what == "closed" else "open"})

    def close(self) -> None:
        return


class Tour:
    def __init__(self, home: Path, engine: Path, model: Path) -> None:
        paths = AppPaths(home).prepare()
        (home / "engine").mkdir(exist_ok=True)
        shutil.copyfile(engine, home / "engine" / engine.name)
        (home / "engine" / engine.name).chmod(0o755)
        shutil.copyfile(model, paths.models / model.name)
        self.app = Application(paths, listener=StandIn)
        self.app.settings.update(lambda s: setattr(s.local, "min_free_ram_mb", 256))
        self.qt = QApplication(sys.argv[:1])
        self.qt.setStyle("Fusion")
        theme.load_fonts()
        self.window = MainWindow(self.app)
        self.window.show()

    def when(self, kind: type[QDialog], act: Any, tries: int = 200) -> None:
        def look(left: int) -> None:
            found = next((w for w in QApplication.topLevelWidgets() if isinstance(w, kind) and w.isVisible()), None)
            if found is not None:
                act(found)
            elif left:
                QTimer.singleShot(50, lambda: look(left - 1))

        look(tries)

    def say(self, text: str, seconds: float = 180) -> None:
        self.window.input.setText(text)
        self.window.send()
        end = time.monotonic() + seconds
        while self.window.busy and time.monotonic() < end:
            QTest.qWait(50)

    def settings(self, tab: str, name: str) -> None:
        page = SettingsWindow(self.window, self.app, tab)
        page.resize(QSize(900, 700))
        page.show()
        shot(page, name)
        page.close()

    def voice(self) -> None:
        """The small bar, and the popup after the phrase with a real answer about this PC."""
        app, w = self.app, self.window
        self.settings("Voice", "voice")
        w.new_conversation()
        w.transcript.clear()
        app.voice_mode.start()
        QTest.qWait(300)
        shot(w.idle_bar, "waiting")
        app.set_cloud_key("groq", "example-key-that-does-not-work", True)
        app.set_mode(Mode.AUTO)
        app.voice_mode.listener.say("H", {"score": 1.0})  # type: ignore[union-attr]
        QTest.qWait(300)
        app._voice_turn("what is the ram usage", CancelToken())
        QTest.qWait(300)
        w.show_state("listening", "Listening, Sir.")
        shot(w, "popup")
        app.voice_mode.stop()
        app.remove_cloud_key("groq")
        app.set_mode(Mode.LOCAL)
        QTest.qWait(300)

    def run(self) -> None:
        app, w = self.app, self.window
        dialog = CreateVaultDialog(w, lambda _p: "")
        dialog.show()
        shot(dialog, "vault")
        dialog.close()
        app.create_vault("example only 4417")
        app.models.approve(next(app.paths.models.glob("*.gguf")))
        QTest.qWait(300)
        app.memories.add("I prefer short answers")
        app.memories.add("My shop is called Blue Door Books", shareable=True)
        w.new_conversation()
        w._pulse()
        shot(w, "main")
        w.toggle_compact()
        shot(w, "compact")
        w.toggle_compact()
        app.settings.update(lambda s: setattr(s.ui, "theme", "crimson"))
        shot(w, "crimson")
        app.settings.update(lambda s: setattr(s.ui, "theme", "neural"))
        QTest.qWait(200)
        self.settings("AI models", "models")
        self.settings("Cloud", "cloud")
        app.set_mode(Mode.LOCAL)
        QTest.qWait(200)
        self.say("What is the capital of France?")
        w._pulse()
        shot(w, "answer")
        lease = app.paths.temp / "Lease agreement.txt"
        lease.write_text(LEASE, encoding="utf-8")
        number = app.documents.add(lease)
        w.new_conversation()
        w._use_document({"id": number, "name": lease.name})
        for _attempt in range(6):  # the small starter model is moody; the picture shows one of its useful answers
            self.say("How much is the monthly rent?")
            said = w.transcript.cards()[-1].text
            if "1200" in said and "%" not in said and "2400" not in said and len(said) < 200:
                break
            w.new_conversation()
            w._use_document({"id": number, "name": lease.name})
        for button in w.transcript.cards()[-1].findChildren(QPushButton):
            if button.text().startswith("Sources"):
                button.click()
        w._pulse()
        shot(w, "sources")
        # The question window appears because Cloud mode is on. The answer here is No, so nothing is sent.
        app.set_cloud_key("groq", "example-key-that-does-not-work", True)
        app.set_mode(Mode.CLOUD)
        w.new_conversation()
        w._use_document({"id": number, "name": lease.name})
        self.when(ConsentDialog, lambda d: (shot(d, "consent"), d.reject()))
        self.say("How much is the monthly rent?")
        app.remove_cloud_key("groq")
        app.set_mode(Mode.LOCAL)
        w.new_conversation()
        self.when(ConfirmDialog, lambda d: (shot(d, "confirm"), d.reject()))
        self.say("open notepad")
        risky = app.paths.root.parent / "Downloads" / "invoice.pdf.exe"
        risky.parent.mkdir(exist_ok=True)
        risky.write_bytes(b"MZ example")
        self.when(ConfirmDialog, lambda d: (shot(d, "risky"), d.reject()))
        self.say(f"open {risky}")
        build_info.PILOT_GATE_PASSED = True
        app.settings.update(lambda s: setattr(s.pilot, "enabled", True))
        self.when(PilotDialog, lambda d: (shot(d, "pilot"), d.reject()))
        self.say("Pilot: open Notepad, then open github.com, then search Google for Python, then close Notepad")
        memory = MemoryManager(w, app)
        memory.show()
        shot(memory, "memory")
        memory.close()
        self.voice()
        self.settings("Security", "security")
        app.backup()
        self.settings("Backup", "backup")
        w.close()


if __name__ == "__main__":
    TARGET.mkdir(parents=True, exist_ok=True)
    Tour(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])).run()
    print(len(list(TARGET.glob("*.png"))), "pictures")  # noqa: T201
