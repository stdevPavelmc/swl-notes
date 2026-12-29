"""The band dial (IDEA.md §4.3): a classic dial scale of the current band, with stations.

Logged stations heard at this time are green, EiBi broadcasts on air now amber. Clicking a name
tunes to it; clicking the scale or a frequency tunes there; a dot (a station without room for its
name) opens a menu. A red pointer with a soft shadow shows where the receiver is.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QMenu, QToolTip, QWidget

from swl_notes.domain import dial
from swl_notes.domain.formats import format_khz

BACKGROUND = QColor("#0b0f0c")
OUTSIDE = QColor("#151a16")  # the 15 % on each side of the band
SCALE = QColor("#e9dcb8")
SCALE_DIM = QColor("#8f876f")
HEARD = QColor("#3dff5a")  # the LED's green: logged in the active session
PAST = QColor("#5ad7ff")  # cyan: logged in an older session (IDEA.md §4.3)
EIBI = QColor("#d9a441")
POINTER = QColor("#ff4a3d")
SIDE = 10  # px left and right of the scale
LINE_Y = 24
HIT = 6  # px around a dot or the line that still counts as a click on it


class BandDial(QWidget):
    tuneRequested = Signal(int)  # Hz
    stationChosen = Signal(int, str)  # Hz, station name

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(84)
        self.setMouseTracking(True)
        self.setAccessibleName(self.tr("Band dial"))
        self.band = (0, 0)
        self.lo = self.hi = 0
        self.stations: list[dial.DialStation] = []
        self.tuned_hz = 0
        self.placements: list[dial.Placement] = []
        self.hover: dial.DialStation | None = None
        self._dirty = True
        self.small = QFont(self.font())
        self.small.setPointSizeF(max(6.5, self.font().pointSizeF() * 0.8))
        self.bold = QFont(self.small)
        self.bold.setBold(True)

    # -- data -------------------------------------------------------------------------------
    def set_band(self, low_hz: int, high_hz: int) -> None:
        if (low_hz, high_hz) != self.band:
            self.band = (low_hz, high_hz)
            self.lo, self.hi = dial.dial_range(low_hz, high_hz)
            self._dirty = True
            self.update()

    def set_stations(self, stations: list[dial.DialStation]) -> None:
        self.stations = stations
        self._dirty = True
        self.update()

    def set_tuned(self, hz: int) -> None:
        if hz != self.tuned_hz:
            self.tuned_hz = hz
            self.update()

    # -- geometry ---------------------------------------------------------------------------
    def x_of(self, hz: float) -> float:
        if self.hi <= self.lo:
            return SIDE
        return SIDE + (hz - self.lo) / (self.hi - self.lo) * (self.width() - 2 * SIDE)

    def hz_at(self, x: float) -> int:
        frac = (x - SIDE) / max(1.0, self.width() - 2 * SIDE)
        hz = self.lo + frac * (self.hi - self.lo)
        step = dial.snap_step(self.lo, self.hi)
        return max(1_000, round(hz / step) * step)

    def row_height(self) -> float:
        return QFontMetricsF(self.small).height() + 1

    def label_top(self) -> float:
        return LINE_Y + 12

    def _layout(self) -> None:
        if self._dirty:
            fm = QFontMetricsF(self.small)
            self.placements = dial.layout(self.stations, self.x_of, fm.horizontalAdvance, self.width())
            self._dirty = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._dirty = True
        super().resizeEvent(event)

    def label_rect(self, p: dial.Placement) -> QRectF:
        h = self.row_height()
        return QRectF(p.x - 2, self.label_top() + p.row * h, p.width + 4, h * len(p.lines))

    def station_at(self, pos: QPointF) -> dial.Placement | None:
        self._layout()
        for p in self.placements:
            if p.row >= 0 and self.label_rect(p).contains(pos):
                return p
        return None

    def dots_at(self, pos: QPointF) -> list[dial.DialStation]:
        """Stations without a label near the point (their dots sit just under the line)."""
        self._layout()
        if abs(pos.y() - (LINE_Y + 4)) > HIT + 2:
            return []
        return [p.station for p in self.placements
                if p.row < 0 and abs(self.x_of(p.station.hz) - pos.x()) <= HIT]

    # -- mouse ------------------------------------------------------------------------------
    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        hit = self.station_at(pos)
        dots = [] if hit else self.dots_at(pos)
        station = hit.station if hit else (dots[0] if dots else None)
        if station is not self.hover:
            self.hover = station
            self.update()
        clickable = station is not None or pos.y() <= LINE_Y + HIT
        self.setCursor(Qt.CursorShape.PointingHandCursor if clickable else Qt.CursorShape.ArrowCursor)
        if station is not None:
            QToolTip.showText(event.globalPosition().toPoint(),
                              f"{format_khz(station.hz)} kHz\n" + "\n".join(station.details), self)
        else:
            QToolTip.hideText()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hover = None
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            return
        pos = event.position()
        hit = self.station_at(pos)
        if hit is not None:
            self.stationChosen.emit(hit.station.hz, hit.station.names[0])
            return
        dots = self.dots_at(pos)
        if dots:
            self.open_menu(self.station_menu(dots), event.globalPosition().toPoint())
            return
        if pos.y() <= LINE_Y + HIT:  # the frequencies and the scale line
            self.tuneRequested.emit(self.hz_at(pos.x()))

    def open_menu(self, menu: QMenu, at) -> None:
        menu.exec(at)

    def station_menu(self, stations: list[dial.DialStation]) -> QMenu:
        menu = QMenu(self)
        for s in stations:
            for name in s.names:
                action = menu.addAction(f"{format_khz(s.hz)}  {name}")
                action.triggered.connect(lambda _=False, hz=s.hz, n=name: self.stationChosen.emit(hz, n))
        return menu

    # -- painting ---------------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # "+20", not "20+", in Arabic and Urdu
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), BACKGROUND)
        if self.hi <= self.lo:
            p.end()
            return
        x_low, x_high = self.x_of(self.band[0]), self.x_of(self.band[1])
        p.fillRect(QRectF(0, 0, x_low, h), OUTSIDE)
        p.fillRect(QRectF(x_high, 0, w - x_high, h), OUTSIDE)

        p.setPen(QPen(SCALE, 1.4))
        p.drawLine(QPointF(self.x_of(self.lo), LINE_Y), QPointF(self.x_of(self.hi), LINE_Y))
        p.setPen(QPen(POINTER.darker(130), 2))
        for x in (x_low, x_high):
            p.drawLine(QPointF(x, LINE_Y - 4), QPointF(x, LINE_Y + 4))
        for tick in dial.ticks(self.lo, self.hi, w - 2 * SIDE):
            x = self.x_of(tick.hz)
            size = (9, 6, 3)[tick.level]
            p.setPen(QPen(SCALE if tick.level < 2 else SCALE_DIM, (2, 1.2, 1)[tick.level]))
            p.drawLine(QPointF(x, LINE_Y - size), QPointF(x, LINE_Y + (size if tick.level == 0 else 0)))
            if tick.label:
                p.setFont(self.bold if tick.level == 0 else self.small)
                p.setPen(SCALE)
                p.drawText(QRectF(x - 40, 0, 80, LINE_Y - 9),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, tick.label)

        self._layout()
        row_h, top = self.row_height(), self.label_top()
        for pl in self.placements:
            s = pl.station
            x = self.x_of(s.hz)
            color = (HEARD if s.in_session else PAST) if s.heard else EIBI
            hovered = s is self.hover
            if pl.row < 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(color if hovered else color.darker(140))
                p.drawEllipse(QRectF(x - 1.5, LINE_Y + 3, 3, 3))
                continue
            y = top + pl.row * row_h
            p.setPen(QPen(color.darker(170), 1))
            p.drawLine(QPointF(x, LINE_Y + 2), QPointF(x, y + 1))
            font = QFont(self.small)
            font.setUnderline(hovered)
            p.setFont(font)
            p.setPen(color.lighter(130) if hovered else color)
            for i, text in enumerate(pl.lines):
                p.drawText(QRectF(pl.x, y + i * row_h, pl.width, row_h),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, text)

        if self.tuned_hz > 0 and self.lo <= self.tuned_hz <= self.hi:
            x = self.x_of(self.tuned_hz)
            shade = QLinearGradient(x - 9, 0, x + 9, 0)
            shade.setColorAt(0, QColor(255, 74, 61, 0))
            shade.setColorAt(0.5, QColor(255, 74, 61, 70))
            shade.setColorAt(1, QColor(255, 74, 61, 0))
            p.fillRect(QRectF(x - 9, 0, 18, h), shade)
            p.setPen(QPen(POINTER, 1.5))
            p.drawLine(QPointF(x, 0), QPointF(x, h))
        p.end()
