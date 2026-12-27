"""The particle core: a slowly turning cloud of light inside instrument rings.

The cloud is a loop of brightness pictures made by tools/make_core.py. The colours come from the current theme, so one file
serves every theme. Pictures are unpacked when first needed and then kept, about 10 MB in all.
"""

import math
import struct
from functools import lru_cache
from importlib import resources

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QRadialGradient

TOP = 90 * 16  # Qt counts arcs from three o'clock, in sixteenths of a degree


def mix(one: str, two: str, part: float) -> str:
    a, b = QColor(one), QColor(two)
    return QColor(*(round(x + (y - x) * part) for x, y in ((a.red(), b.red()), (a.green(), b.green()), (a.blue(), b.blue())))).name()


def table(colours: list[str], strength: float) -> list[int]:
    """Turns brightness 0 to 255 into a colour: clear, deep, middle, hot."""
    stops = [(0.0, colours[0]), (0.32, colours[1]), (0.60, colours[2]), (0.82, colours[3]), (1.0, colours[4])]
    found = []
    for value in range(256):
        light = min(1.0, value / 255 * strength)
        for (low, one), (high, two) in zip(stops, stops[1:], strict=False):
            if light <= high:
                colour = QColor(mix(one, two, (light - low) / (high - low)))
                break
        colour.setAlphaF(min(1.0, light * 2.6))
        found.append(colour.rgba())
    return found


class Cloud:
    def __init__(self) -> None:
        self.data = resources.files("ultron").joinpath("assets/core.bin").read_bytes()
        mark, self.size, self.count = struct.unpack_from("<4sHH", self.data)
        if mark != b"CORE":
            raise ValueError("core.bin is not the expected file")
        lengths = struct.unpack_from(f"<{self.count}I", self.data, 8)
        at = 8 + 4 * self.count
        self.places = []
        for length in lengths:
            self.places.append((at, at + length))
            at += length
        self.ready: dict[int, bytes] = {}

    def frame(self, number: int, colours: list[int]) -> QImage:
        number %= self.count
        if number not in self.ready:
            start, end = self.places[number]
            image = QImage.fromData(self.data[start:end]).convertToFormat(QImage.Format.Format_Grayscale8)
            line, side = image.bytesPerLine(), self.size
            whole = bytes(image.constBits())
            self.ready[number] = b"".join(whole[y * line : y * line + side] for y in range(side)) if line != side else whole
        image = QImage(self.ready[number], self.size, self.size, self.size, QImage.Format.Format_Indexed8)
        image.setColorTable(colours)
        return image


@lru_cache(maxsize=1)
def cloud() -> Cloud:
    return Cloud()


def _pen(colour: str, width: float, alpha: float = 1.0) -> QPen:
    ink = QColor(colour)
    ink.setAlphaF(alpha)
    return QPen(ink, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)


def _arc(p: QPainter, radius: float, start: float, length: float) -> None:
    p.drawArc(QRectF(200 - radius, 200 - radius, 2 * radius, 2 * radius), TOP - round(start * 16), -round(length * 16))


def draw_rings(p: QPainter, bright: str, deep: str) -> None:
    """The parts that stand still, in a square of 400 by 400."""
    glow = QRadialGradient(QPointF(200, 200), 196)
    for stop, colour, alpha in ((0, bright, 0.62), (0.30, bright, 0.40), (0.62, bright, 0.13), (0.8, deep, 0.16), (1, deep, 0)):
        ink = QColor(colour)
        ink.setAlphaF(alpha)
        glow.setColorAt(stop, ink)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QPointF(200, 200), 196, 196)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for index in range(180):
        long = index % 15 == 0
        p.setPen(_pen(bright, 2.4 if long else 1.0, 0.95 if long else 0.42))
        angle = math.radians(index * 2)
        inner, outer = (180, 197) if long else (186, 192)
        p.drawLine(
            QPointF(200 + inner * math.sin(angle), 200 - inner * math.cos(angle)),
            QPointF(200 + outer * math.sin(angle), 200 - outer * math.cos(angle)),
        )
    p.setPen(_pen(bright, 1.0, 0.35))
    p.drawEllipse(QPointF(200, 200), 170, 170)
    p.drawEllipse(QPointF(200, 200), 126, 126)
    p.setPen(_pen(bright, 0.8, 0.22))
    p.drawEllipse(QPointF(200, 200), 142, 142)
    p.drawEllipse(QPointF(200, 200), 108, 108)
    p.setPen(_pen(bright, 2.6, 0.85))
    for start, length in ((262, 104), (36, 62), (150, 74)):
        _arc(p, 170, start, length)


def draw_moving(p: QPainter, bright: str, angle: float) -> None:
    p.setPen(_pen(bright, 5.0, 0.30))
    for index in range(20):
        _arc(p, 156, angle + index * 18, 11)
    p.setPen(_pen(bright, 1.8, 0.62))
    for start, length in ((300, 74), (118, 40), (196, 58)):
        _arc(p, 142, start - angle * 1.6, length)
    p.setPen(_pen(bright, 1.4, 0.45))
    for start, length in ((20, 66), (170, 96)):
        _arc(p, 126, start + angle * 2.2, length)
