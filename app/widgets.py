"""Reusable custom-painted widgets for the GameMix UI."""
from __future__ import annotations

from collections import deque
from typing import Optional

from PySide6.QtCore import Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QConicalGradient, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QSlider,
                               QVBoxLayout, QWidget)

from app import theme


def label(text: str = "", name: Optional[str] = None, wrap: bool = False) -> QLabel:
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


class Card(QFrame):
    def __init__(self, title: str = "", parent: Optional[QWidget] = None, object_name: str = "Card") -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 18, 20, 20)
        self.body.setSpacing(12)
        if title:
            self.body.addWidget(label(title.upper(), "CardTitle"))


class StatusPill(QLabel):
    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setObjectName("Pill")
        self._color = theme.DIM
        self.set_status(text, theme.DIM)

    def set_status(self, text: str, color: str) -> None:
        self._color = color
        self.setText(f'<span style="color:{color}">●</span>&nbsp;&nbsp;{text}')


class VolumeRing(QWidget):
    """Circular gauge: current Spotify volume with target marker."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._target = 0.0
        self._connected = False
        self._color = QColor(theme.ACCENT)
        self.setMinimumSize(190, 190)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(210, 210)

    def set_values(self, value: Optional[float], target: float, color: str, connected: bool) -> None:
        new_value = value if value is not None else 0.0
        if (abs(new_value - self._value) > 1e-4 or abs(target - self._target) > 1e-4
                or color != self._color.name() or connected != self._connected):
            self._value, self._target, self._connected = new_value, target, connected
            self._color = QColor(color)
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height()) - 16
        rect = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        start_angle, span = 225 * 16, -270 * 16
        thickness = 14.0

        # glow
        glow = QColor(self._color)
        glow.setAlpha(28 if self._connected else 0)
        p.setPen(QPen(glow, thickness + 12, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, start_angle, int(span * self._value))

        p.setPen(QPen(QColor(theme.SURFACE_3), thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, start_angle, span)

        if self._connected and self._value > 0.001:
            grad = QConicalGradient(rect.center(), 225)
            light = QColor(self._color).lighter(135)
            grad.setColorAt(0.0, light)
            grad.setColorAt(0.75, self._color)
            grad.setColorAt(1.0, light)
            p.setPen(QPen(grad, thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(rect, start_angle, int(span * self._value))

        # target tick
        if self._connected:
            import math

            ang = math.radians(225 - 270 * self._target)
            r_out, r_in = side / 2 + 9, side / 2 - 9
            c = rect.center()
            p.setPen(QPen(QColor(theme.TEXT), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(c.x() + r_in * math.cos(ang), c.y() - r_in * math.sin(ang)),
                       QPointF(c.x() + r_out * math.cos(ang), c.y() - r_out * math.sin(ang)))

        p.setPen(QColor(theme.TEXT if self._connected else theme.DIM))
        f = QFont(self.font())
        f.setPointSizeF(30)
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        text = f"{round(self._value * 100)}%" if self._connected else "—"
        p.drawText(rect.adjusted(0, -14, 0, -14), Qt.AlignmentFlag.AlignCenter, text)
        f.setPointSizeF(8.5)
        f.setWeight(QFont.Weight.DemiBold)
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.4)
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        sub = f"TARGET {round(self._target * 100)}%" if self._connected else "SPOTIFY NOT FOUND"
        p.drawText(rect.adjusted(0, 44, 0, 44), Qt.AlignmentFlag.AlignCenter, sub)
        p.end()


class ActivityMeter(QWidget):
    """Scrolling bar meter of Discord output level; turns amber when speech is detected."""

    BARS = 32

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._levels: deque[float] = deque([0.0] * self.BARS, maxlen=self.BARS)
        self._speaking = False
        self._active = False
        self.setMinimumHeight(64)

    def push(self, level_db: float, speaking: bool, active: bool) -> None:
        norm = max(0.0, min(1.0, (level_db + 60.0) / 50.0))
        self._levels.append(norm)
        self._speaking, self._active = speaking, active
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        gap = 4.0
        bar_w = max(2.0, (w - gap * (self.BARS - 1)) / self.BARS)
        color = QColor(theme.WARNING if self._speaking else theme.ACCENT)
        if not self._active:
            color = QColor(theme.DIM)
        for i, lvl in enumerate(self._levels):
            x = i * (bar_w + gap)
            bh = max(4.0, lvl * h)
            y = (h - bh) / 2
            grad = QLinearGradient(0, y, 0, y + bh)
            top = QColor(color).lighter(130)
            fade = 0.35 + 0.65 * (i / (self.BARS - 1))
            top.setAlphaF(fade)
            c2 = QColor(color)
            c2.setAlphaF(fade)
            grad.setColorAt(0, top)
            grad.setColorAt(1, c2)
            path = QPainterPath()
            path.addRoundedRect(QRectF(x, y, bar_w, bh), bar_w / 2, bar_w / 2)
            p.fillPath(path, grad)
        p.end()


class ToggleSwitch(QAbstractButton):
    """Animated on/off switch."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(44, 24)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def setChecked(self, checked: bool) -> None:  # noqa: N802 (Qt API)
        super().setChecked(checked)
        self._anim.stop()
        self._pos = 1.0 if checked else 0.0
        self.update()

    def _get_knob(self) -> float:
        return self._pos

    def _set_knob(self, value: float) -> None:
        self._pos = value
        self.update()

    knob = Property(float, _get_knob, _set_knob)

    def sizeHint(self) -> QSize:
        return QSize(44, 24)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QColor(theme.SURFACE_3)
        on = QColor(theme.ACCENT)
        r = track.red() + (on.red() - track.red()) * self._pos
        g = track.green() + (on.green() - track.green()) * self._pos
        b = track.blue() + (on.blue() - track.blue()) * self._pos
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(int(r), int(g), int(b)))
        if not self.isEnabled():
            p.setOpacity(0.4)
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 12, 12)
        p.setBrush(QColor("white"))
        x = 3 + self._pos * (self.width() - 24)
        p.drawEllipse(QRectF(x, 3, 18, 18))
        p.end()


class SwitchRow(QWidget):
    toggled = Signal(bool)

    def __init__(self, title: str, caption: str = "") -> None:
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 0, 4)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addWidget(label(title, "ValueLarge"))
        if caption:
            text.addWidget(label(caption, "Caption", wrap=True))
        row.addLayout(text, 1)
        self.switch = ToggleSwitch()
        self.switch.toggled.connect(self.toggled)
        row.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)

    def isChecked(self) -> bool:  # noqa: N802
        return self.switch.isChecked()

    def setChecked(self, value: bool) -> None:  # noqa: N802
        self.switch.setChecked(value)


class PercentSlider(QWidget):
    valueChanged = Signal(int)

    def __init__(self, title: str, caption: str = "") -> None:
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 2, 0, 2)
        outer.setSpacing(6)
        head = QHBoxLayout()
        head.addWidget(label(title, "ValueLarge"))
        head.addStretch(1)
        self._value_label = label("0%", "ValueLarge")
        head.addWidget(self._value_label)
        outer.addLayout(head)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setPageStep(5)
        self.slider.valueChanged.connect(self._changed)
        outer.addWidget(self.slider)
        if caption:
            outer.addWidget(label(caption, "Hint", wrap=True))

    def _changed(self, v: int) -> None:
        self._value_label.setText(f"{v}%")
        self.valueChanged.emit(v)

    def value(self) -> int:
        return self.slider.value()

    def setValue(self, v: int) -> None:  # noqa: N802
        self.slider.setValue(int(v))
        self._value_label.setText(f"{int(v)}%")


class BigButton(QPushButton):
    def __init__(self, title: str, hint: str, checkable: bool = False, danger: bool = False) -> None:
        super().__init__()
        self.setObjectName("BigButton")
        self.setCheckable(checkable)
        self.setProperty("danger", danger)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(4)
        self.title_label = label(title, "BigButtonTitle")
        self.hint_label = label(hint, "BigButtonHint")
        for w in (self.title_label, self.hint_label):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            lay.addWidget(w)

    def set_texts(self, title: str, hint: str) -> None:
        self.title_label.setText(title)
        self.hint_label.setText(hint)


class InfoTile(Card):
    def __init__(self, title: str) -> None:
        super().__init__(title)
        self.body.setSpacing(6)
        self.value = label("—", "ValueLarge")
        self.caption = label("", "Caption")
        self.value.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.body.addWidget(self.value)
        self.body.addWidget(self.caption)
        self.body.addStretch(1)

    def set(self, value: str, caption: str = "", color: Optional[str] = None) -> None:
        self.value.setText(value)
        self.value.setStyleSheet(f"color: {color};" if color else "")
        self.caption.setText(caption)
