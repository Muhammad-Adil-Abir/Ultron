"""Draws ULTRON's own icon, an aperture around a crimson core, and saves it as a Windows .ico file."""

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication, QImage, QPainter, QPen, QPolygonF, QRadialGradient

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def point(radius: float, degrees: float) -> QPointF:
    return QPointF(radius * math.cos(math.radians(degrees)), radius * math.sin(math.radians(degrees)))


def draw(size: int) -> Image.Image:
    image = QImage(size, size, QImage.Format.Format_RGBA8888)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(size / 2, size / 2)
    p.scale(size / 200, size / 200)
    small = size <= 24
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#0B0B0D"))
    p.drawEllipse(QRectF(-98, -98, 196, 196))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#C8203A"), 18 if small else 9))
    p.drawEllipse(QRectF(-88, -88, 176, 176) if small else QRectF(-91, -91, 182, 182))
    if not small:
        for i in range(8):
            start = i * 45
            blade = QPolygonF([point(80, start), point(80, start + 40), point(34, start + 78), point(34, start + 34)])
            p.setPen(QPen(QColor("#E0354C"), 2.5 if size >= 48 else 4))
            p.setBrush(QColor("#26262C" if i % 2 else "#1B1B20"))
            p.drawPolygon(blade)
    core = QRadialGradient(QPointF(0, 0), 46 if small else 40)
    core.setColorAt(0, QColor("#FFC9C4"))
    core.setColorAt(0.35, QColor("#E0354C"))
    core.setColorAt(1, QColor("#8E1024"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(core))
    radius = 46 if small else 36
    p.drawEllipse(QRectF(-radius, -radius, radius * 2, radius * 2))
    p.end()
    return Image.frombuffer("RGBA", (size, size), bytes(image.constBits()), "raw", "RGBA", image.bytesPerLine(), 1).copy()


def main() -> None:
    app = QGuiApplication(sys.argv[:1])
    target = Path(sys.argv[1])
    pictures = [draw(s) for s in SIZES]
    pictures[-1].save(target, sizes=[(s, s) for s in SIZES], append_images=pictures[:-1])
    pictures[-1].save(target.with_suffix(".png"))
    del app


if __name__ == "__main__":
    main()
