# SPDX-License-Identifier: GPL-3.0-or-later
"""7-segment LED frequency display (IDEA.md §4.5).

Ten digits in Hz (up to 9.999 GHz) grouped in threes, always green on black, leading zeros dim.
Segments are drawn with QPainter (no fonts).

Mouse: click the upper half of a digit = +1, lower half = −1; wheel up/down = ±1. Carry and
borrow work as on a real counter (9 + 1 → 0 and +1 to the left) because the step is simply
±10^n on the whole value, clamped to the display range.
Keyboard: ←/→ choose the digit, ↑/↓ change it, typing a number in kHz + Enter sets it, and a
double click opens the same entry field.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QRegularExpression, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPolygonF, QRegularExpressionValidator
from PySide6.QtWidgets import QApplication, QLineEdit, QSizePolicy, QWidget

from swl_notes.domain.formats import format_khz, parse_khz

DIGITS = 10
MAX_HZ = 10**DIGITS - 1
ON = QColor("#3dff5a")
OFF = QColor("#0d2a12")
BACKGROUND = QColor("#050805")
# Segments a b c d e f g for each digit.
SEGMENTS = {
    0: "1111110", 1: "0110000", 2: "1101101", 3: "1111001", 4: "0110011",
    5: "1011011", 6: "1011111", 7: "1110000", 8: "1111111", 9: "1111011",
}
DOT_AFTER = (0, 3, 6)  # separators after these positions: 0.000.000.000


def step_value(value: int, power: int, delta: int, low: int = 0, high: int = MAX_HZ) -> int:
    """Add ``delta`` × 10^power with carry/borrow, clamped to [low, high]."""
    return max(low, min(high, value + delta * 10**power))


def digit_polygons(x0: float, y0: float, w: float, h: float) -> list[QPolygonF]:
    """The 7 hexagonal segments of a slanted digit in the box (x0, y0, w, h)."""
    t, sk = w * 0.17, w * 0.10  # thickness, slant
    g = t * 0.18  # gap between segments

    def p(x: float, y: float) -> QPointF:
        return QPointF(x0 + x + sk * (1 - y / h), y0 + y)

    def hs(x1: float, x2: float, y: float) -> QPolygonF:
        return QPolygonF([p(x1 + g, y), p(x1 + g + t / 2, y - t / 2), p(x2 - g - t / 2, y - t / 2),
                          p(x2 - g, y), p(x2 - g - t / 2, y + t / 2), p(x1 + g + t / 2, y + t / 2)])

    def vs(x: float, y1: float, y2: float) -> QPolygonF:
        return QPolygonF([p(x, y1 + g), p(x + t / 2, y1 + g + t / 2), p(x + t / 2, y2 - g - t / 2),
                          p(x, y2 - g), p(x - t / 2, y2 - g - t / 2), p(x - t / 2, y1 + g + t / 2)])

    left, right = t / 2 + 1, w - sk - t / 2 - 1
    top, mid, bottom = t / 2 + 1, h / 2, h - t / 2 - 1
    return [hs(left, right, top), vs(right, top, mid), vs(right, mid, bottom), hs(left, right, bottom),
            vs(left, mid, bottom), vs(left, top, mid), hs(left, right, mid)]


class FrequencyDisplay(QWidget):
    frequencyChanged = Signal(int)  # any change (programmatic or user)
    edited = Signal(int)  # changes made by the user only

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._value = 0
        self.low, self.high = 0, MAX_HZ
        self.hover: tuple[int, bool] | None = None  # (position, upper half)
        self.cursor_pos = 5  # keyboard-selected digit (0 = leftmost); default 1 kHz digit
        self._wheel_rest = 0
        self._last_click: tuple[int, int] | None = None  # (position, delta) for double-click undo
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumHeight(48)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setToolTip(self.tr(
            "Click the upper/lower half of a digit or use the wheel to change it.\n"
            "←/→ choose a digit, ↑/↓ change it; type a value in kHz and press Enter;\n"
            "double-click to type the frequency."
        ))
        self.setAccessibleName(self.tr("Frequency"))
        self.editor = QLineEdit(self)
        self.editor.setValidator(QRegularExpressionValidator(QRegularExpression(r"^\d{0,7}([.,]\d{0,3})?$"), self))
        self.editor.setPlaceholderText(self.tr("kHz"))
        self.editor.hide()
        self.editor.returnPressed.connect(self._commit_editor)
        self.editor.editingFinished.connect(self._close_editor)
        self.editor.installEventFilter(self)

    # -- value ---------------------------------------------------------------------
    def frequency_hz(self) -> int:
        return self._value

    def set_frequency_hz(self, hz: int, user: bool = False) -> None:
        hz = max(self.low, min(self.high, int(hz)))
        if hz == self._value:
            return
        self._value = hz
        self._update_accessible()
        self.update()
        self.frequencyChanged.emit(hz)
        if user:
            self.edited.emit(hz)

    def set_range(self, low: int, high: int) -> None:
        """Limits, e.g. the radio's range when hamlib reports it."""
        self.low, self.high = max(0, low), min(MAX_HZ, high)
        self.set_frequency_hz(self._value)

    def step(self, position: int, delta: int) -> None:
        self.set_frequency_hz(step_value(self._value, DIGITS - 1 - position, delta, self.low, self.high), user=True)

    def clear(self) -> None:
        self.set_frequency_hz(0)

    def _update_accessible(self) -> None:
        self.setAccessibleDescription(f"{format_khz(self._value)} kHz" if self._value else "")

    # -- geometry ------------------------------------------------------------------
    def _metrics(self) -> tuple[float, float, float, float]:
        """(digit height, digit width, dot width, left margin)."""
        h = self.height() - 8
        w = h * 0.58
        dot = h * 0.055 * 3.4
        unit = h * 0.45
        total = DIGITS * w + len(DOT_AFTER) * dot + unit
        margin = max(6.0, (self.width() - total) / 2)
        return h, w, dot, margin

    def content_width(self) -> int:
        """Width of the digits and the unit at the fixed height, with a small margin."""
        h = self.height() - 8 if self.maximumHeight() == self.minimumHeight() else 64
        w, dot, unit = h * 0.58, h * 0.055 * 3.4, h * 0.45
        return int(DIGITS * w + len(DOT_AFTER) * dot + unit + 16)

    def digit_rect(self, position: int) -> QRectF:
        h, w, dot, x = self._metrics()
        for i in range(position):
            x += w + (dot if i in DOT_AFTER else 0)
        return QRectF(x, 4, w, h)

    def hit(self, pos: QPointF) -> tuple[int, bool] | None:
        """Digit under ``pos`` and whether it is in the upper half."""
        for i in range(DIGITS):
            r = self.digit_rect(i)
            if r.left() <= pos.x() < r.right() and r.top() <= pos.y() <= r.bottom():
                return i, pos.y() < r.center().y()
        return None

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(560, 70)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(380, 48)

    # -- painting ------------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # "+20", not "20+", in Arabic and Urdu
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), BACKGROUND)
        text = f"{self._value:0{DIGITS}d}"
        first = next((i for i, c in enumerate(text) if c != "0"), DIGITS - 1)
        h, w, dot, _ = self._metrics()
        for i, ch in enumerate(text):
            rect = self.digit_rect(i)
            lit = i >= first
            if self.hover and self.hover[0] == i and self.isEnabled():
                self._paint_hover(painter, rect, self.hover[1])
            for seg, poly in zip(SEGMENTS[int(ch)], digit_polygons(rect.x(), rect.y(), w, h)):
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(ON if lit and seg == "1" else OFF)
                painter.drawPolygon(poly)
            if self.hasFocus() and i == self.cursor_pos:
                painter.fillRect(QRectF(rect.x() + w * 0.1, rect.bottom() + 1, w * 0.7, 2), ON)
            if i in DOT_AFTER:
                r = h * 0.055
                painter.setBrush(ON if i + 1 > first else OFF)
                painter.drawEllipse(QPointF(rect.right() + r * 1.4, rect.bottom() - r * 1.6), r, r)
        unit_rect = QRectF(self.digit_rect(DIGITS - 1).right() + 6, 4, h * 0.45, h)
        font = QFont(self.font())
        font.setPixelSize(max(9, int(h * 0.22)))
        painter.setFont(font)
        painter.setPen(ON.darker(115))
        painter.drawText(unit_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, "Hz")

    def _paint_hover(self, painter: QPainter, rect: QRectF, upper: bool) -> None:
        half = QRectF(rect.x(), rect.y() if upper else rect.center().y(), rect.width(), rect.height() / 2)
        painter.fillRect(half, QColor(61, 255, 90, 28))
        font = QFont(self.font())
        font.setPixelSize(max(8, int(rect.height() * 0.13)))
        painter.setFont(font)
        painter.setPen(QColor(61, 255, 90, 150))
        arrow_rect = QRectF(rect.x(), rect.y() if upper else rect.bottom() - rect.height() * 0.18,
                            rect.width(), rect.height() * 0.18)
        painter.drawText(arrow_rect, Qt.AlignmentFlag.AlignCenter, "▲" if upper else "▼")

    # -- mouse ---------------------------------------------------------------------
    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        hover = self.hit(event.position())
        if hover != self.hover:
            self.hover = hover
            self.update()

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self.hover = None
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        hit = self.hit(event.position())
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if hit:
            position, upper = hit
            delta = 1 if upper else -1
            before = self._value
            self.cursor_pos = position
            self.step(position, delta)
            self._last_click = (position, self._value - before)
            self._click_timer.start(QApplication.doubleClickInterval())

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        # The first click of the double click already stepped the digit: undo it.
        if self._last_click and self._click_timer.isActive():
            self.set_frequency_hz(self._value - self._last_click[1], user=True)
        self._last_click = None
        self.open_editor()

    def wheelEvent(self, event) -> None:  # noqa: N802
        hit = self.hit(event.position())
        position = hit[0] if hit else self.cursor_pos
        self._wheel_rest += event.angleDelta().y()
        notches = int(self._wheel_rest / 120)
        if notches:
            self._wheel_rest -= notches * 120
            self.cursor_pos = position
            self.step(position, notches)
        event.accept()

    # -- keyboard ------------------------------------------------------------------
    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Left:
            self.cursor_pos = max(0, self.cursor_pos - 1)
        elif key == Qt.Key.Key_Right:
            self.cursor_pos = min(DIGITS - 1, self.cursor_pos + 1)
        elif key == Qt.Key.Key_Up:
            self.step(self.cursor_pos, 1)
        elif key == Qt.Key.Key_Down:
            self.step(self.cursor_pos, -1)
        elif key == Qt.Key.Key_PageUp:
            self.step(self.cursor_pos, 10)
        elif key == Qt.Key.Key_PageDown:
            self.step(self.cursor_pos, -10)
        elif event.text() and event.text() in "0123456789.,":
            self.open_editor(initial=event.text())
            return
        else:
            return super().keyPressEvent(event)
        self.update()

    # -- direct entry --------------------------------------------------------------
    def open_editor(self, initial: str | None = None) -> None:
        self.editor.setGeometry(self.rect().adjusted(6, 6, -6, -6))
        font = QFont(self.font())
        font.setPixelSize(max(12, int(self.height() * 0.42)))
        self.editor.setFont(font)
        self.editor.setText(initial if initial is not None else (format_khz(self._value) if self._value else ""))
        self.editor.show()
        self.editor.setFocus()
        if initial is None:
            self.editor.selectAll()

    def _commit_editor(self) -> None:
        try:
            self.set_frequency_hz(parse_khz(self.editor.text()), user=True)
        except ValueError:
            pass
        self._close_editor()

    def _close_editor(self) -> None:
        if not self.editor.isHidden():  # isVisible() is False while the window is not shown
            self.editor.hide()
            self.setFocus()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if (obj is self.editor and event.type() == event.Type.ShortcutOverride
                and event.key() == Qt.Key.Key_Escape):
            event.accept()  # Esc closes the entry field instead of triggering the window's Esc
            return True
        if obj is self.editor and event.type() == event.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.editor.blockSignals(True)
            self._close_editor()
            self.editor.blockSignals(False)
            return True
        return super().eventFilter(obj, event)
