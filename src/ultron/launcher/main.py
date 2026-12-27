"""Starts ULTRON: checks its files, allows one copy, opens the window, and reports start problems clearly."""

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

from ultron import __version__
from ultron.core.errors import UltronError
from ultron.core.logs import install_crash_logging


def _arguments(args: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ULTRON", description="Portable AI desktop assistant")
    parser.add_argument("--version", action="store_true", help="print the version and stop")
    parser.add_argument("--diagnose", metavar="FILE", help="write facts for troubleshooting to a file and stop")
    parser.add_argument("--self-test", metavar="FILE", help="open the real window, exercise it, write the results to a file and stop")
    return parser.parse_args(args)


def _show_error(text: str) -> None:
    """A plain window for problems that happen before the interface exists."""
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication.instance() or QApplication(sys.argv[:1])
    box = QMessageBox()
    box.setWindowTitle("ULTRON")
    box.setText(text)
    box.exec()
    del app


def main(argv: list[str] | None = None) -> int:
    options = _arguments(sys.argv[1:] if argv is None else argv)
    if options.version:
        print(__version__)  # noqa: T201
        return 0
    install_crash_logging()
    from ultron.app import Application

    try:
        app = Application()
    except UltronError as exc:
        if options.diagnose or options.self_test:
            Path(options.diagnose or options.self_test).write_text(
                json.dumps({"error": exc.user_message, "detail": exc.detail}), encoding="utf-8"
            )
        else:
            _show_error(exc.user_message)
        return 1
    if options.diagnose:
        try:
            Path(options.diagnose).write_text(json.dumps(app.diagnostics(), indent=1), encoding="utf-8")
        finally:
            app.close()
        return 0
    return _window(app, options.self_test)


def _window(app: Any, self_test: str | None) -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from ultron.interface import theme
    from ultron.interface.main_window import MainWindow

    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ULTRON.Portable")
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("ULTRON")
    qt.setStyle("Fusion")
    qt.setQuitOnLastWindowClosed(False)
    theme.load_fonts()
    icon = Path(__file__).resolve().parent.parent / "assets" / "ultron.ico"
    if icon.is_file():
        qt.setWindowIcon(QIcon(str(icon)))
    window = MainWindow(app)
    window.show()
    report = app.check_files()
    if report.available and not report.ok:
        logging.getLogger(__name__).error("program files do not match: %s", [*report.changed, *report.missing, *report.unexpected][:10])
        window.notice("Some of my program files do not match, Sir. Please run the program check in Settings, Security.")
    if self_test:
        from ultron.launcher.self_test import SelfTest

        window._self_test = SelfTest(window, Path(self_test))  # type: ignore[attr-defined]
    else:
        QTimer.singleShot(0, window.first_run)
    code = qt.exec()
    app.close()
    return int(code)


def console_main() -> None:
    """Entry for the packaged launcher. Hard exit avoids waiting for a stuck sound driver or helper thread."""
    code = 1
    try:
        code = main()
    finally:
        logging.shutdown()
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                try:
                    stream.flush()
                except OSError, ValueError:
                    pass
        os._exit(code)
