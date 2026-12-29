# SPDX-License-Identifier: GPL-3.0-or-later
"""S-meter: a needle meter on the LED panel (IDEA.md §4.6).

Scale S1 … S9 | +20 +40 +60 dB on an arc: S0–S9 takes the left half (6 dB per S unit, white) and
S9…S9+60 dB the right half (blue). The red needle follows the radio's level, gliding like a real
movement; under the scale, yellow ticks mark the lowest and highest levels and a green triangle the
60 s moving average. All of it restarts when the frequency changes.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from swl_notes.cat.levels import format_s_meter
from swl_notes.domain.smeter import Levels, SMeterStats

S0_DB = -54.0
TOP_DB = 60.0
S_TICKS = ((-54, ""), (-48, "1"), (-42, ""), (-36, "3"), (-30, ""), (-24, "5"), (-18, ""), (-12, "7"),
           (-6, ""), (0, "9"))
PLUS_TICKS = ((10, ""), (20, "+20"), (30, ""), (40, "+40"), (50, ""), (60, "+60"))
FACE = QColor("#050805")  # the LED panel's black
WHITE = QColor("#e8e8e0")
PLUS = QColor("#4d8dff")  # over S9, as on the radio's own meter
NEEDLE = QColor("#ff3b30")
MIN_PEAK = QColor("#ffd54f")
AVERAGE = QColor("#3dff5a")  # the LED's green
HALF_ANGLE = math.radians(36)  # the scale spans ±36° around the vertical
ARC_TOP = 27.0  # px from the top to the middle of the arc
GLIDE_MS = 30
GLIDE = 0.35  # share of the way to the new level per frame


def scale_x(db: float) -> float:
    """Position 0…1 along the scale for a level in dB relative to S9."""
    db = max(S0_DB, min(TOP_DB, db))
    if db <= 0:
        return 0.5 * (db - S0_DB) / -S0_DB
    return 0.5 + 0.5 * db / TOP_DB


def _pen(color: QColor, width: float, cap: Qt.PenCapStyle = Qt.PenCapStyle.FlatCap) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(cap)
    return pen


class SMeter(QWidget):
    levelsChanged = Signal(object)  # Levels | None

    def __init__(self, parent=None, clock=time.monotonic) -> None:
        super().__init__(parent)
        self.stats = SMeterStats()
        self.clock = clock
        self.available = False
        self.reason = ""
        self.needle_db = S0_DB  # where the needle is drawn; glides toward the level
        self.glide = QTimer(self)
        self.glide.setInterval(GLIDE_MS)
        self.glide.timeout.connect(self._glide_step)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedSize(250, 72)
        self.setAccessibleName(self.tr("S-meter"))
        self.set_available(False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(250, 72)

    # -- data ----------------------------------------------------------------------
    def set_available(self, available: bool, reason: str | None = None) -> None:
        """Without a level from CAT the meter is dimmed, with the reason in the tooltip."""
        self.available = available
        self.reason = "" if available else (reason or self.tr(
            "The signal meter works with radios that report their level by CAT."))
        self.setEnabled(available)
        if not available:
            self.reset()
        self._update_tooltip()
        self.update()

    def add_level(self, db: float, t: float | None = None) -> None:
        self.stats.add(db, self.clock() if t is None else t)
        self._move_needle()
        self.levelsChanged.emit(self.stats.levels())

    def reset(self) -> None:
        self.stats.reset()
        self._move_needle()
        self.levelsChanged.emit(None)

    def levels(self) -> Levels | None:
        return self.stats.levels()

    def target_db(self) -> float:
        lv = self.levels()
        return lv.now if lv is not None and self.available else S0_DB

    def _move_needle(self) -> None:
        self._update_tooltip()
        if not self.isVisible():
            self.needle_db = self.target_db()  # nothing to animate
        elif not self.glide.isActive():
            self.glide.start()
        self.update()

    def _glide_step(self) -> None:
        target = self.target_db()
        self.needle_db += (target - self.needle_db) * GLIDE
        if abs(target - self.needle_db) < 0.2:
            self.needle_db = target
            self.glide.stop()
        self.update()

    def summary(self) -> str:
        lv = self.levels()
        if lv is None:
            return self.tr("no reading") if self.available else self.tr("S-meter: needs a radio with CAT")
        return self.tr("now {now} · 60 s average {avg} · min {min} · peak {peak}").format(
            now=format_s_meter(lv.now), avg=format_s_meter(lv.avg),
            min=format_s_meter(lv.min), peak=format_s_meter(lv.peak))

    def _update_tooltip(self) -> None:
        lines = [self.summary()]
        if self.available:
            lines.append(self.tr("Yellow ticks: lowest and highest level · green triangle: 60 s average.\n"
                                 "They start again when the frequency changes."))
        else:
            lines.append(self.reason)
        self.setToolTip("\n".join(lines))

    # -- geometry ------------------------------------------------------------------
    def pivot(self) -> tuple[QPointF, float]:
        """The needle's pivot (below the face) and the arc's radius."""
        radius = (self.width() / 2 - 22) / math.sin(HALF_ANGLE)
        return QPointF(self.width() / 2, ARC_TOP + radius), radius

    def angle(self, frac: float) -> float:
        return -HALF_ANGLE + 2 * HALF_ANGLE * frac

    def point(self, frac: float, r: float) -> QPointF:
        c, _ = self.pivot()
        a = self.angle(frac)
        return QPointF(c.x() + r * math.sin(a), c.y() - r * math.cos(a))

    # -- painting ------------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # "+20", not "20+", in Arabic and Urdu
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), FACE)
        glow = QRadialGradient(self.width() / 2, self.height() * 1.4, self.width() * 0.75)
        glow.setColorAt(0, QColor(255, 255, 240, 22))
        glow.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(self.rect(), glow)
        c, radius = self.pivot()
        dim = 1.0 if self.available else 0.35

        def faded(color: QColor) -> QColor:
            color = QColor(color)
            color.setAlphaF(color.alphaF() * dim)
            return color

        span = math.degrees(2 * HALF_ANGLE)
        arc = QRectF(c.x() - radius, c.y() - radius, 2 * radius, 2 * radius)
        for f0, f1, color, width in ((0.0, 0.5, WHITE, 2.2), (0.5, 1.0, PLUS, 3.2)):
            p.setPen(_pen(faded(color), width))
            start = 90 + math.degrees(HALF_ANGLE) - f0 * span
            p.drawArc(arc, int(start * 16), int(-(f1 - f0) * span * 16))
        big = QFont(self.font())
        big.setPixelSize(12)
        big.setBold(True)
        small = QFont(big)
        small.setPixelSize(11)
        for db, label in S_TICKS + PLUS_TICKS:
            f = scale_x(db)
            color = WHITE if db <= 0 else PLUS
            p.setPen(_pen(faded(color), 1.6 if label else 1.1))
            p.drawLine(self.point(f, radius), self.point(f, radius + (7 if label else 4)))
            if label:
                at = self.point(f, radius + 15)
                p.setFont(big if db <= 0 else small)
                p.drawText(QRectF(at.x() - 16, at.y() - 8, 32, 14), Qt.AlignmentFlag.AlignCenter, label)
        p.setPen(faded(WHITE))
        p.setFont(big)
        p.drawText(QRectF(4, 2, 20, 16), Qt.AlignmentFlag.AlignLeft, "S")

        lv = self.levels()
        if lv is not None and self.available:
            p.setPen(_pen(MIN_PEAK, 2.2))
            for db in (lv.min, lv.peak):
                f = scale_x(db)
                p.drawLine(self.point(f, radius - 3), self.point(f, radius - 10))
            f = scale_x(lv.avg)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(AVERAGE)
            p.drawPolygon(QPolygonF([self.point(f, radius - 3), self.point(f - 0.025, radius - 13),
                                     self.point(f + 0.025, radius - 13)]))
        f = scale_x(self.needle_db)
        from_bottom = (c.y() - self.height()) / math.cos(self.angle(f))
        p.setPen(_pen(faded(NEEDLE), 2.2, Qt.PenCapStyle.RoundCap))
        p.drawLine(self.point(f, from_bottom), self.point(f, radius + 9))
        p.end()
