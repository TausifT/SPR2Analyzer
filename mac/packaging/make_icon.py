"""Draws the app icon (an SPR dip curve on a rounded square) and writes an .icns file."""
import math
import os
import subprocess
import sys
import tempfile

from PySide6 import QtCore, QtGui


def draw(size: int) -> QtGui.QImage:
    img = QtGui.QImage(size, size, QtGui.QImage.Format_ARGB32)
    img.fill(QtCore.Qt.transparent)
    p = QtGui.QPainter(img)
    p.setRenderHint(QtGui.QPainter.Antialiasing)
    s = size / 1024
    grad = QtGui.QLinearGradient(0, 0, 0, size)
    grad.setColorAt(0, QtGui.QColor("#4c6ef5"))
    grad.setColorAt(1, QtGui.QColor("#2b3fae"))
    p.setBrush(grad)
    p.setPen(QtCore.Qt.NoPen)
    p.drawRoundedRect(QtCore.QRectF(100 * s, 100 * s, 824 * s, 824 * s), 185 * s, 185 * s)
    path = QtGui.QPainterPath()
    for i in range(201):
        x = i / 200
        y = 0.82 - 0.62 * math.exp(-((x - 0.55) / 0.11) ** 2) - 0.08 * (x < 0.22) * (1 - x / 0.22)
        pt = QtCore.QPointF((200 + 624 * x) * s, (180 + 560 * (1 - y)) * s)
        path.moveTo(pt) if i == 0 else path.lineTo(pt)
    p.setBrush(QtCore.Qt.NoBrush)
    p.setPen(QtGui.QPen(QtGui.QColor("white"), 56 * s, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
    p.drawPath(path)
    p.end()
    return img


def main(out: str) -> None:
    app = QtGui.QGuiApplication([])  # noqa: F841 (needed for QPainter)
    with tempfile.TemporaryDirectory() as tmp:
        iconset = os.path.join(tmp, "icon.iconset")
        os.mkdir(iconset)
        for base in (16, 32, 128, 256, 512):
            draw(base).save(os.path.join(iconset, f"icon_{base}x{base}.png"))
            draw(base * 2).save(os.path.join(iconset, f"icon_{base}x{base}@2x.png"))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", out], check=True)


if __name__ == "__main__":
    main(sys.argv[1])
