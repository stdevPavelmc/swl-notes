# SPDX-License-Identifier: GPL-3.0-or-later
"""Band list of the band box (IDEA.md §4.4): broadcast, CB and FM on the left, HF amateur on the right.

Clicking a band tunes to its bottom edge with its usual mode. Bands that do not exist in the
listener's ITU region are shown greyed out, so both columns look the same in every region.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QPoint, Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from swl_notes.domain.bands import EXTENDED, BandChoice

translate = QCoreApplication.translate

STYLE = """
#bandPicker { background: #050805; border: 1px solid #1f5a2a; border-radius: 6px; }
#bandPicker QLabel { color: #3dff5a; font-family: monospace; }
#bandPicker QLabel[role="head"] { color: #8fbf95; font-family: sans-serif; font-weight: bold; padding: 2px 6px; }
#bandPicker QLabel[role="band"] { font-weight: bold; }
#bandPicker QLabel[role="range"] { color: #2f9a45; }
#bandPicker QLabel[role="mode"] { color: #8fbf95; border: 1px solid #1f5a2a; border-radius: 3px; padding: 0 4px; }
#bandPicker QLabel[off="true"] { color: #2a3a2c; border-color: #1a241b; }
#bandPicker QFrame[state="current"] { background: #1d4d27; border-radius: 3px; }
#bandPicker QFrame[state="hover"] { background: #12301a; border-radius: 3px; }
#bandPicker QLabel[role="foot"] { color: #6c8f71; font-family: sans-serif; }
"""


def range_text(choice: BandChoice) -> str:
    lo, hi = choice.low_hz / 1000, choice.high_hz / 1000
    if lo >= 30_000:
        return f"{lo / 1000:g}–{hi / 1000:g} MHz"
    return f"{lo:g}–{hi:g}"


def region_text(region: str) -> str:
    return {
        "1": translate("BandPicker", "Region 1 (Europe, Africa)"),
        "2": translate("BandPicker", "Region 2 (Americas)"),
        "3": translate("BandPicker", "Region 3 (Asia, Oceania)"),
    }.get(region, translate("BandPicker", "Extended (all regions)"))


class BandRow(QFrame):
    clicked = Signal(object)  # BandChoice

    def __init__(self, choice: BandChoice, region: str, parent=None) -> None:
        super().__init__(parent)
        self.choice = choice
        grid = QGridLayout(self)
        grid.setContentsMargins(6, 1, 6, 1)
        grid.setHorizontalSpacing(10)
        self.labels = []
        for col, (text, role, width) in enumerate(((choice.label, "band", 42), (range_text(choice), "range", 128),
                                                   (choice.mode, "mode", 0))):
            label = QLabel(text)
            label.setProperty("role", role)
            label.setProperty("off", "true" if not choice.available else "false")
            if width:
                label.setMinimumWidth(width)
            align = Qt.AlignmentFlag.AlignRight if role == "mode" else Qt.AlignmentFlag.AlignLeft
            grid.addWidget(label, 0, col, align)
            self.labels.append(label)
        if choice.available:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(translate("BandPicker", "{range} kHz · tunes to {start} kHz in {mode}").format(
                range=range_text(choice), start=f"{choice.start_hz / 1000:g}", mode=choice.mode))
        else:
            self.setToolTip(translate("BandPicker", "Not a band in {region}").format(region=region_text(region)))
        self.set_state("")

    def set_state(self, state: str) -> None:
        self.setProperty("state", state)
        self.style().unpolish(self)
        self.style().polish(self)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self.choice.available and self.rect().contains(event.position().toPoint()):
            self.clicked.emit(self.choice)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.parent().window().hover_row(self)


class BandPicker(QFrame):
    """Popup with the two band columns; ``chosen`` carries the clicked :class:`BandChoice`."""

    chosen = Signal(object)

    def __init__(self, columns: tuple[tuple[BandChoice, ...], tuple[BandChoice, ...]], current_code: str,
                 region: str = EXTENDED, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("bandPicker")
        self.setStyleSheet(STYLE)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.current_code = current_code
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 8)
        outer.setSpacing(4)
        cols = QHBoxLayout()
        cols.setSpacing(18)
        outer.addLayout(cols)
        self.columns: list[list[BandRow]] = []
        titles = (translate("BandPicker", "Broadcast"), translate("BandPicker", "Amateur radio (HF)"))
        for title, choices in zip(titles, columns, strict=True):
            box = QVBoxLayout()
            box.setSpacing(1)
            head = QLabel(title)
            head.setProperty("role", "head")
            box.addWidget(head)
            rows = []
            for choice in choices:
                row = BandRow(choice, region, self)
                row.clicked.connect(self._choose)
                box.addWidget(row)
                rows.append(row)
            box.addStretch(1)
            cols.addLayout(box)
            self.columns.append(rows)
        foot = QLabel(translate("BandPicker", "{region} · kHz · click: tune to the start of the band · Esc: close")
                      .format(region=region_text(region)))
        foot.setProperty("role", "foot")
        outer.addWidget(foot)
        self.cursor: tuple[int, int] | None = None
        for c, rows in enumerate(self.columns):
            for r, row in enumerate(rows):
                if row.choice.code == current_code:
                    self.cursor = (c, r)
        if self.cursor is None:
            self.cursor = (0, next(i for i, row in enumerate(self.columns[0]) if row.choice.available))
        self._paint()

    # -- state ------------------------------------------------------------------------
    def row(self, col: int, index: int) -> BandRow:
        return self.columns[col][index]

    def find(self, code: str) -> BandRow | None:
        return next((row for rows in self.columns for row in rows if row.choice.code == code), None)

    def _paint(self) -> None:
        for c, rows in enumerate(self.columns):
            for r, row in enumerate(rows):
                if row.choice.code == self.current_code:
                    row.set_state("current")
                elif (c, r) == self.cursor:
                    row.set_state("hover")
                else:
                    row.set_state("")

    def hover_row(self, row: BandRow) -> None:
        if not row.choice.available:
            return
        for c, rows in enumerate(self.columns):
            if row in rows:
                self.cursor = (c, rows.index(row))
        self._paint()

    def _choose(self, choice: BandChoice) -> None:
        self.chosen.emit(choice)
        self.close()

    # -- keyboard ---------------------------------------------------------------------
    def move_cursor(self, dcol: int, drow: int) -> None:
        col, index = self.cursor
        if dcol:
            col = max(0, min(len(self.columns) - 1, col + dcol))
            index = min(index, len(self.columns[col]) - 1)
            step = -1  # land on the nearest available row, looking upwards first
        else:
            step = drow
            index += drow
        rows = self.columns[col]
        for candidate in [*range(index, -1 if step < 0 else len(rows), step), *range(index, len(rows))]:
            if 0 <= candidate < len(rows) and rows[candidate].choice.available:
                self.cursor = (col, candidate)
                break
        self._paint()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        moves = {Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1), Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0)}
        if key in moves:
            self.move_cursor(*moves[key])
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            row = self.row(*self.cursor)
            if row.choice.available:
                self._choose(row.choice)
        elif key == Qt.Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    def popup_under(self, anchor: QWidget) -> None:
        """Show right-aligned under ``anchor`` (the band box), kept on the screen."""
        self.adjustSize()
        pos = anchor.mapToGlobal(QPoint(anchor.width() - self.width(), anchor.height() + 4))
        screen = anchor.screen().availableGeometry()
        pos.setX(max(screen.left(), min(pos.x(), screen.right() - self.width())))
        if pos.y() + self.height() > screen.bottom():
            pos.setY(anchor.mapToGlobal(QPoint(0, 0)).y() - self.height() - 4)
        self.move(pos)
        self.show()
        self.setFocus()
