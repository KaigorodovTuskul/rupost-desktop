"""Draw the application icon and write a multi-size .ico.

Run after changing the drawing code:

    uv run python tools/make_icon.py
"""

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QBuffer, QByteArray, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)

SIZES = (16, 24, 32, 48, 64, 128, 256)
TARGET = Path(__file__).resolve().parents[1] / "src" / "rupost_desktop" / "assets" / "rupost.ico"


def render(size: int) -> QImage:
    image = QImage(size, size, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    scale = size / 256

    gradient = QLinearGradient(0, 0, 0, size)
    gradient.setColorAt(0.0, QColor("#2f7ff5"))
    gradient.setColorAt(1.0, QColor("#1450b4"))
    painter.setPen(Qt.NoPen)
    painter.setBrush(gradient)
    painter.drawRoundedRect(QRectF(0, 0, size, size), 58 * scale, 58 * scale)

    left, top = 44 * scale, 68 * scale
    width, height = 168 * scale, 120 * scale
    painter.setBrush(QColor("#ffffff"))
    painter.drawRoundedRect(QRectF(left, top, width, height), 14 * scale, 14 * scale)

    flap = QPainterPath()
    flap.moveTo(left + 18 * scale, top + 20 * scale)
    flap.lineTo(left + width / 2, top + height * 0.66)
    flap.lineTo(left + width - 18 * scale, top + 20 * scale)
    pen = QPen(QColor("#1450b4"), max(1.5, 13 * scale))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(flap)
    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    array = QByteArray()
    buffer = QBuffer(array)
    buffer.open(QBuffer.WriteOnly)
    image.save(buffer, "PNG")
    buffer.close()
    return bytes(array)


def build_ico(images: list[bytes]) -> bytes:
    """ICO container with PNG payloads, which Vista and later accept directly."""
    count = len(images)
    entries = b""
    offset = 6 + 16 * count
    for data, size in zip(images, SIZES, strict=True):
        side = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return struct.pack("<HHH", 0, 1, count) + entries + b"".join(images)


def main() -> int:
    app = QGuiApplication([])  # noqa: F841
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_bytes(build_ico([png_bytes(render(size)) for size in SIZES]))
    print(f"{TARGET} ({TARGET.stat().st_size} bytes, sizes: {', '.join(map(str, SIZES))})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
