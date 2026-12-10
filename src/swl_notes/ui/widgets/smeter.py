# SPDX-License-Identifier: GPL-3.0-or-later
"""S-meter: current level and 60 s average bars, min/peak marks (IDEA.md §4.6).

Scale S1 … S9 | +10 +20 +40 +60 dB: S0–S9 takes the left half (6 dB per S unit) and
S9…S9+60 dB the right half, which is shaded.
"""

from __future__ import annotations

import time

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from swl_notes.cat.levels import format_s_meter
from swl_notes.domain.smeter import Levels, SMeterStats
from swl_notes.ui import theme

S0_DB = -54.0
TOP_DB = 60.0
S_TICKS = ((-48, "1"), (-36, "3"), (-24, "5"), (-12, "7"), (0, "9"))
PLUS_TICKS = ((10, "+10"), (20, "+20"), (40, "+40"), (60, "+60"))


def scale_x(db: float) -> float:
    """Position 0…1 along the scale for a level in dB relative to S9."""
    db = max(S0_DB, min(TOP_DB, db))
    if db <= 0:
        return 0.5 * (db - S0_DB) / -S0_DB
    return 0.5 + 0.5 * db / TOP_DB


class SMeter(QWidget):
    levelsChanged = Signal(object)  # Levels | None

    def __init__(self, parent=None, clock=time.monotonic) -> None:
        super().__init__(parent)
        self.stats = SMeterStats()
        self.clock = clock
        self.available = False
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(58)
        self.set_available(False)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(600, 62)

    # -- data ----------------------------------------------------------------------
    def set_available(self, available: bool, reason: str | None = None) -> None:
        """Without a level from CAT the meter is shown disabled, with the reason in a tooltip."""
        self.available = available
        self.setEnabled(available)
        self.setToolTip("" if available else (reason or self.tr(
            "The signal meter works with radios that report their level by CAT.")))
        if not available:
            self.reset()
        self.update()

    def add_level(self, db: float, t: float | None = None) -> None:
        self.stats.add(db, self.clock() if t is None else t)
        self.update()
        self.levelsChanged.emit(self.stats.levels())

    def reset(self) -> None:
        self.stats.reset()
        self.update()
        self.levelsChanged.emit(None)

    def levels(self) -> Levels | None:
        return self.stats.levels()

    def summary(self) -> str:
        lv = self.levels()
        if lv is None:
            return self.tr("no reading") if self.available else self.tr("S-meter: needs a radio with CAT")
        return self.tr("now {now} · 60 s average {avg} · min {min} · peak {peak}").format(
            now=format_s_meter(lv.now), avg=format_s_meter(lv.avg),
            min=format_s_meter(lv.min), peak=format_s_meter(lv.peak))

    # -- painting ------------------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = theme.is_dark()
        pal = self.palette()
        text_color = pal.color(pal.ColorGroup.Disabled if not self.available else pal.ColorGroup.Active,
                               pal.ColorRole.WindowText)
        font = QFont(self.font())
        font.setPixelSize(11)
        p.setFont(font)

        left, right = 8.0, self.width() - 8.0
        width = right - left
        text_h = 15.0
        p.setPen(text_color)
        p.drawText(QRectF(left, 0, width, text_h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   self.summary())
        p.drawText(QRectF(left, 0, width, text_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self.tr("Signal"))

        track = QRectF(left, text_h + 3, width, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1b1d1f") if dark else QColor("#2a2d30"))
        p.drawRoundedRect(track, 3, 3)
        over = QRectF(left + width * 0.5, track.top(), width * 0.5, track.height())
        p.setBrush(QColor(255, 60, 60, 60 if self.available else 25))
        p.drawRect(over)

        lv = self.levels()
        if lv is not None and self.available:
            # 60 s average (dim, full height), then current level (bright, middle band).
            p.setBrush(QColor(52, 168, 83, 110))
            p.drawRect(QRectF(left, track.top(), width * scale_x(lv.avg), track.height()))
            grad = QLinearGradient(left, 0, right, 0)
            grad.setColorAt(0.0, QColor("#2ecc40"))
            grad.setColorAt(0.5, QColor("#d4e157"))
            grad.setColorAt(0.75, QColor("#ffb300"))
            grad.setColorAt(1.0, QColor("#ff5252"))
            p.setBrush(grad)
            p.drawRect(QRectF(left, track.top() + 4, width * scale_x(lv.now), track.height() - 8))
            pen = QPen(QColor("#ffd54f"), 2)
            p.setPen(pen)
            for db in (lv.min, lv.peak):
                x = left + width * scale_x(db)
                p.drawLine(int(x), int(track.top() - 2), int(x), int(track.bottom() + 2))

        p.setPen(text_color)
        y = track.bottom() + 3
        for db, label in S_TICKS + PLUS_TICKS:
            x = left + width * scale_x(db)
            color = QColor("#e53935") if db > 0 and self.available else text_color
            p.setPen(color)
            p.drawLine(int(x), int(track.bottom()), int(x), int(track.bottom() + 3))
            box_x = min(max(x - 20, 0.0), self.width() - 40.0)  # keep edge labels inside
            p.drawText(QRectF(box_x, y, 40, 14), Qt.AlignmentFlag.AlignCenter, label)
        p.end()
