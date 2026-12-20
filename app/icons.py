"""App / tray icons, painted in code so no binary assets are required at runtime."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap

ICON_DIR = Path(__file__).resolve().parent.parent / "resources" / "icons"


def paint_logo(size: int, badge: Optional[str] = None) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = float(size)
    bg = QPainterPath()
    bg.addRoundedRect(QRectF(0, 0, s, s), s * 0.24, s * 0.24)
    grad = QLinearGradient(0, 0, s, s)
    grad.setColorAt(0, QColor("#2E8BFF"))
    grad.setColorAt(1, QColor("#00C6FF"))
    p.fillPath(bg, grad)
    heights = [0.38, 0.62, 0.86, 0.54, 0.30]
    n = len(heights)
    margin, gap = s * 0.18, s * 0.06
    bar_w = (s - 2 * margin - gap * (n - 1)) / n
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("white"))
    for i, h in enumerate(heights):
        bh = (s - 2 * margin) * h
        x = margin + i * (bar_w + gap)
        y = (s - bh) / 2
        p.drawRoundedRect(QRectF(x, y, bar_w, bh), bar_w / 2, bar_w / 2)
    if badge:
        r = s * 0.34
        p.setBrush(QColor("#080B11"))
        p.drawEllipse(QRectF(s - r - s * 0.02, s - r - s * 0.02, r + s * 0.04, r + s * 0.04))
        p.setBrush(QColor(badge))
        p.drawEllipse(QRectF(s - r, s - r, r, r))
    p.end()
    return pm


def app_icon(badge: Optional[str] = None) -> QIcon:
    icon = QIcon()
    for size in (16, 20, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(paint_logo(size, badge))
    return icon
