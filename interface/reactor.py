"""The core in the middle of the window. It shows what ULTRON is doing.

The theme decides how it looks: a particle cloud in instrument rings, or the aperture of the Crimson Reactor theme, where
the outer ticks show CPU use and the ring shows RAM. Still parts are drawn once and reused, so the movement costs very little.
"""

import math
import time
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QHideEvent, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap, QRadialGradient, QResizeEvent, QShowEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

from ultron.interface import particles, theme

FPS = 30
BLADES, TICKS = 9, 72


@dataclass(frozen=True)
class Motion:
    opening: float  # how far the aperture opens
    size: float  # how large the particle cloud is
    light: float  # how bright it is
    turn_seconds: float  # 0 = still
    kind: str = "normal"


MOTIONS = {
    "ready": Motion(40, 1.0, 1.12, 26),
    "listening": Motion(78, 1.08, 1.3, 14),
    "thinking": Motion(56, 0.96, 1.18, 5),
    "speaking": Motion(90, 1.1, 1.36, 9),
    "acting": Motion(66, 1.0, 1.2, 8),
    "approval": Motion(48, 0.98, 1.0, 0, "warning"),
    "offline": Motion(22, 0.9, 0.7, 0, "off"),
}


@dataclass(frozen=True)
class Look:
    hot: str
    mid: str
    deep: str
    ring: str
    edge: str
    colours: tuple[str, ...]


def look_of(state: str) -> Look:
    t, kind = theme.current, MOTIONS[state].kind
    deepest, deep, mid, warm, hot = t.core_colours
    if kind == "warning":
        deepest, deep, mid, warm, hot = (theme_mix(t.back, t.warning, part) for part in (0.1, 0.4, 0.85, 1.0, 1.0))
        hot = theme_mix(t.warning, t.text, 0.6)
    elif kind == "off":
        deepest, deep, mid, warm, hot = (theme_mix(t.back, t.quiet, part) for part in (0.08, 0.25, 0.5, 0.75, 1.0))
    ring = {"normal": t.bright, "warning": t.warning, "off": t.edge}[kind]
    return Look(warm, mid, deep, ring, theme_mix(deep, mid, 0.25), (deepest, deep, mid, warm, hot))


theme_mix = particles.mix


def _point(radius: float, degrees: float) -> QPointF:
    angle = math.radians(degrees - 90)
    return QPointF(200 + radius * math.cos(angle), 200 + radius * math.sin(angle))


class Reactor(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(150, 150)
        self.state = "ready"
        self.cpu = 0.0
        self.ram = 0.0
        self.reduced_motion = False
        self.frames = 0
        self._opening = MOTIONS["ready"].opening
        self._from = self._opening
        self._change_at = 0.0
        self._angle = 0.0
        self._last = time.perf_counter()
        self.level: Callable[[], float] | None = None  # loudness of the microphone, 0 to 1, while listening
        self._swell = 0.0
        self._size = self._from_size = MOTIONS["ready"].size
        self._colours: list[int] = []
        self._look = look_of("ready")
        self._back: QPixmap | None = None
        self._back_key: tuple[object, ...] = ()
        self._timer = QTimer(self)
        self._timer.setInterval(1000 // FPS)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._name()

    def sizeHint(self) -> QSize:
        return QSize(372, 372)

    # State -------------------------------------------------------------------------------------------
    def set_state(self, state: str) -> None:
        if state == self.state or state not in MOTIONS:
            return
        self._from, self._from_size, self._change_at = self._opening, self._size, time.perf_counter()
        self.state = state
        if self.reduced_motion:
            self._opening, self._size = MOTIONS[state].opening, MOTIONS[state].size
        self._recolour()
        self._name()
        self._refresh()

    def set_readings(self, cpu: float, ram: float) -> None:
        if abs(cpu - self.cpu) >= 1 or abs(ram - self.ram) >= 0.5:
            self.cpu, self.ram = max(0.0, min(100.0, cpu)), max(0.0, min(100.0, ram))
            self._name()
            self.update()

    def set_reduced_motion(self, on: bool) -> None:
        self.reduced_motion = on
        if on:
            self._opening, self._size, self._swell = MOTIONS[self.state].opening, MOTIONS[self.state].size, 0.0
        self._refresh()

    def retint(self) -> None:
        """The theme changed."""
        self._back = None
        self._recolour()
        self.update()

    def _recolour(self) -> None:
        self._look = look_of(self.state)
        self._colours = particles.table(list(self._look.colours), MOTIONS[self.state].light) if theme.current.core == "particles" else []

    def _name(self) -> None:
        words = {"ready": "standby", "approval": "needs approval", "offline": "stopped"}.get(self.state, self.state)
        self.setAccessibleName(f"Core: {words}. CPU {self.cpu:.0f} percent, RAM {self.ram:.0f} percent.")

    # Movement ----------------------------------------------------------------------------------------
    @property
    def animating(self) -> bool:
        return self._timer.isActive()

    def _moving(self) -> bool:
        motion = MOTIONS[self.state]
        return abs(self._opening - motion.opening) > 0.05 or motion.turn_seconds > 0

    def _refresh(self) -> None:
        run = self.isVisible() and not self.reduced_motion and self._moving()
        if run and not self._timer.isActive():
            self._last = time.perf_counter()
            self._timer.start()
        elif not run:
            self._timer.stop()
        self.update()

    def _tick(self) -> None:
        now = time.perf_counter()
        step, self._last = min(now - self._last, 0.1), now
        look = MOTIONS[self.state]
        if look.turn_seconds:
            self._angle = (self._angle + 360 * step / look.turn_seconds) % 7200
        heard = min(1.0, self.level()) if self.level is not None and self.state == "listening" else 0.0
        self._swell += (heard - self._swell) * 0.35
        part = min(1.0, (now - self._change_at) / 0.3)
        smooth = part * part * (3 - 2 * part)
        self._opening = self._from + (look.opening - self._from) * smooth
        self._size = self._from_size + (look.size - self._from_size) * smooth
        slow = part >= 1.0 and self.state == "ready"  # nearly still: a third of the frames is enough
        wanted = 1000 // (FPS // 3 if slow else FPS)
        if self._timer.interval() != wanted:
            self._timer.setInterval(wanted)
        if not self._moving():
            self._timer.stop()
        self.update()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self._refresh()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self._timer.stop()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._back = None

    # Drawing -----------------------------------------------------------------------------------------
    def _canvas(self, side: int) -> tuple[QPixmap, QPainter]:
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(round(side * ratio), round(side * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(side / 400, side / 400)
        return pixmap, p

    def paintEvent(self, event: QPaintEvent) -> None:
        self.frames += 1
        side = min(self.width(), self.height())
        if side < 20:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate((self.width() - side) / 2, (self.height() - side) / 2)
        if theme.current.core == "particles":
            self._paint_particles(painter, side)
        else:
            self._paint_aperture(painter, side)
        painter.end()

    # The particle cloud ------------------------------------------------------------------------------
    def _paint_particles(self, painter: QPainter, side: int) -> None:
        if not self._colours:
            self._recolour()
        key = (side, self.devicePixelRatioF(), self.state, "particles")
        if self._back is None or key != self._back_key:
            self._back, p = self._canvas(side)
            particles.draw_rings(p, self._look.ring, self._look.colours[1])
            p.end()
            self._back_key = key
        painter.drawPixmap(0, 0, self._back)
        painter.scale(side / 400, side / 400)
        particles.draw_moving(painter, self._look.ring, self._angle * 0.25)
        cloud = particles.cloud()
        picture = cloud.frame(int(self._angle / 360 * cloud.count), self._colours)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        width = 300 * self._size * (1 + 0.12 * self._swell)
        painter.drawImage(QRectF(200 - width / 2, 200 - width / 2, width, width), picture)

    # The aperture ------------------------------------------------------------------------------------
    def _instrument(self, side: int) -> QPixmap:
        look, t = self._look, theme.current
        lit = round(TICKS * self.cpu / 100)
        key = (side, self.devicePixelRatioF(), self.state, lit, round(self.ram))
        if self._back is not None and key == self._back_key:
            return self._back
        pixmap, p = self._canvas(side)
        glow = QRadialGradient(QPointF(200, 200), 198)
        tint, clear = QColor(look.mid), QColor(look.mid)
        tint.setAlphaF(0.22)
        clear.setAlphaF(0)
        glow.setColorAt(0.55, tint)
        glow.setColorAt(1, clear)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(200, 200), 198, 198)
        for index in range(TICKS):
            on = index < lit
            p.setPen(QPen(QColor(look.ring if on else t.frame), 3 if on else 2))
            p.drawLine(_point(164, index * 5), _point(186 if index % 6 == 0 else 178, index * 5))
        ring = QRectF(50, 50, 300, 300)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(t.line), 7))
        p.drawEllipse(ring)
        if self.ram > 0:
            p.setPen(QPen(QColor(look.ring), 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(ring, 90 * 16, -round(self.ram * 3.6 * 16))
        p.setPen(QPen(QColor(t.frame), 1.5))
        p.setBrush(QColor(theme_mix(t.back, t.panel, 0.5)))
        p.drawEllipse(QPointF(200, 200), 134, 134)
        p.end()
        self._back, self._back_key = pixmap, key
        return pixmap

    def _paint_aperture(self, painter: QPainter, side: int) -> None:
        look, t = self._look, theme.current
        painter.drawPixmap(0, 0, self._instrument(side))
        painter.scale(side / 400, side / 400)
        opening = self._opening + 14 * self._swell
        core = QRadialGradient(QPointF(200, 200), opening + 14)
        for stop, colour in ((0, look.hot), (0.38, look.mid), (1, look.deep)):
            core.setColorAt(stop, QColor(colour))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(core)
        painter.drawEllipse(QPointF(200, 200), opening + 14, opening + 14)
        painter.translate(200, 200)
        painter.rotate(self._angle / 4)
        painter.translate(-200, -200)
        painter.setPen(QPen(QColor(look.edge), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        step = 360 / BLADES
        circle = QRectF(72, 72, 256, 256)
        for index in range(BLADES):
            start = index * step
            blade = QPainterPath(_point(128, start))
            blade.arcTo(circle, 90 - start, -(step - 3))
            blade.lineTo(_point(opening, start + step + 62))
            blade.lineTo(_point(opening, start + 62))
            blade.closeSubpath()
            painter.setBrush(QColor(theme_mix(t.panel, t.raised, 0.6) if index % 2 else theme_mix(t.raised, t.line, 0.4)))
            painter.drawPath(blade)
