import pytest
from PySide6.QtWidgets import QApplication

from ultron.interface import theme
from ultron.interface.workers import Job


@pytest.fixture(scope="session")
def qapp_args():
    return ["ultron-tests"]


@pytest.fixture
def window(qtbot, app, qapp):
    from ultron.interface.main_window import MainWindow

    qapp.setStyle("Fusion")
    theme.load_fonts()
    qapp.setProperty("scale", None)
    w = MainWindow(app)
    w.closing = True  # the test owns the application object
    w.show()
    qtbot.waitExposed(w)
    yield w
    w.cancel.cancel()
    Job.stop_all()
    w.timer.stop()
    w.hide()
    w.deleteLater()
    QApplication.processEvents()
