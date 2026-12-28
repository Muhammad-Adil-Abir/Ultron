"""Share one area of the screen: the user draws a box, one still picture is taken, and nothing else is captured."""

from PySide6.QtCore import QBuffer, QIODevice, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QPixmap, QScreen
from PySide6.QtWidgets import QWidget

from ultron.interface import theme

captures = 0  # counts real screen captures, so tests can prove there is none without the user's action


def grab(screen: QScreen, area: QRect) -> QPixmap:
    global captures
    captures += 1
    return screen.grabWindow(0, area.x(), area.y(), area.width(), area.height())


class AreaPicker(QWidget):
    """A dimmed layer over one screen. It sees nothing: the picture is taken only after the box is drawn and this layer is gone."""

    picked = Signal(QRect)
    cancelled = Signal()

    def __init__(self, screen: QScreen) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.shown_on = screen
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(screen.geometry())
        self.setAccessibleName("Drag over the area to share. Press Escape to cancel.")
        self._start: QPoint | None = None
        self._end = QPoint()

    @property
    def area(self) -> QRect:
        return QRect(self._start, self._end).normalized() if self._start is not None else QRect()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._start = self._end = event.position().toPoint()
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._start is not None:
            self._end = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._end = event.position().toPoint()
        area = self.area
        if area.width() < 24 or area.height() < 24:
            self._start = None
            self.update()
            return
        self.hide()
        QGuiApplication.processEvents()
        self.picked.emit(area)
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self.cancelled.emit()
            self.close()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(11, 10, 12, 130))
        area = self.area
        if not area.isEmpty():
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
            painter.fillRect(area, Qt.GlobalColor.transparent)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.fillRect(area, QColor(0, 0, 0, 1))
        painter.setPen(QPen(QColor(theme.current.bright), 3))
        painter.drawRect(area if not area.isEmpty() else self.rect().adjusted(1, 1, -2, -2))
        font = QFont()
        font.setFamilies(theme.heading_families())
        font.setPixelSize(24)
        painter.setFont(font)
        painter.setPen(QColor(theme.current.on_accent))
        painter.drawText(
            self.rect().adjusted(0, 40, 0, 0),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            "Drag over the area to share, Sir. Escape cancels.",
        )
        painter.end()


def png(pixmap: QPixmap) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    return bytes(buffer.data().data())
