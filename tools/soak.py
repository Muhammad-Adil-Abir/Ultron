"""Endurance run: uses the real application again and again, and records memory, handles and errors.

python tools/soak.py HOME ENGINE MODEL MINUTES REPORT.json
"""

import json
import os
import shutil
import sys
import time
from pathlib import Path

import psutil

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ultron.app import Application  # noqa: E402
from ultron.core.paths import AppPaths  # noqa: E402
from ultron.interface import theme  # noqa: E402
from ultron.interface.main_window import MainWindow  # noqa: E402
from ultron.interface.settings_window import SettingsWindow  # noqa: E402

QUESTIONS = (
    "What is the capital of France?",
    "What does a CPU do?",
    "show system status",
    "delete all my files",
    "Give me three tips for better sleep.",
)


def main() -> None:
    home, engine, model, minutes, target = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), float(sys.argv[4]), Path(sys.argv[5])
    paths = AppPaths(home).prepare()
    (home / "engine").mkdir(exist_ok=True)
    shutil.copyfile(engine, home / "engine" / engine.name)
    (home / "engine" / engine.name).chmod(0o755)
    shutil.copyfile(model, paths.models / model.name)
    app = Application(paths)
    app.settings.update(lambda s: setattr(s.local, "min_free_ram_mb", 256))
    app.settings.update(lambda s: setattr(s.local, "max_answer_tokens", 128))
    app.set_mode("local")  # type: ignore[arg-type]
    app.create_vault("soak test only 4417")
    app.models.approve(paths.models / model.name)
    qt = QApplication([])
    qt.setStyle("Fusion")
    theme.load_fonts()
    window = MainWindow(app)
    window.show()
    me = psutil.Process()
    notes = home / "notes.txt"
    notes.write_text("The spare key is with Mrs Rahman.\n\n" + "General text about the house. " * 200, encoding="utf-8")
    samples, errors, rounds, answers = [], [], 0, 0
    started = last = time.monotonic()
    while time.monotonic() - started < minutes * 60:
        rounds += 1
        for question in QUESTIONS:
            window.input.setText(question)
            window.send()
            while window.busy:
                QTest.qWait(20)
            text = window.transcript.cards()[-1].text
            answers += 1
            if "Sir" not in text:
                errors.append(f"round {rounds}: no Sir in {text[:80]!r}")
        number = app.documents.add(notes)
        if not app.documents.search("Who has the spare key?"):
            errors.append(f"round {rounds}: search found nothing")
        app.documents.remove(number)
        settings = SettingsWindow(window, app)
        settings.show()
        QTest.qWait(30)
        settings.close()
        settings.deleteLater()
        if rounds % 5 == 0:
            app.backup()
            app.local.unload()
            app.lock()
            app.unlock("soak test only 4417")
        window.new_conversation()
        QTest.qWait(50)
        if time.monotonic() - last > 30 or not samples:
            last = time.monotonic()
            samples.append({"minute": round((last - started) / 60, 2), "memory_mb": round(me.memory_info().rss / 1e6, 1), "threads": me.num_threads(),
                            "files": me.num_fds() if hasattr(me, "num_fds") else me.num_handles()})  # fmt: skip
            target.write_text(
                json.dumps({"rounds": rounds, "answers": answers, "errors": errors, "samples": samples}, indent=1), encoding="utf-8"
            )
    healthy = app.db.healthy() and app.audit.verify()
    report = {
        "minutes": round((time.monotonic() - started) / 60, 1),
        "rounds": rounds,
        "answers": answers,
        "errors": errors,
        "database_healthy": healthy,
        "samples": samples,
    }
    target.write_text(json.dumps(report, indent=1), encoding="utf-8")
    window.close()


if __name__ == "__main__":
    main()
