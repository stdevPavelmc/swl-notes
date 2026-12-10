# SPDX-License-Identifier: GPL-3.0-or-later
"""Input fields of a listening: frequency (temporary), station, mode, language and SINPO."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QRegularExpression, Qt, QTimer, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from swl_notes.cat.modes import SWL_MODES
from swl_notes.db.store import UNID, StationCandidate
from swl_notes.domain.formats import format_khz
from swl_notes.ui import theme

AUTO_FILL_DELAY_MS = 400


def default_languages() -> tuple[str, ...]:
    """IDEA.md §4.7 initial list, in the interface language."""
    return (
        QCoreApplication.translate("Languages", "Spanish"),
        QCoreApplication.translate("Languages", "English"),
        QCoreApplication.translate("Languages", "Portuguese"),
        QCoreApplication.translate("Languages", "French"),
        QCoreApplication.translate("Languages", "Arabic"),
        QCoreApplication.translate("Languages", "Chinese (Mandarin)"),
        QCoreApplication.translate("Languages", "Russian"),
        QCoreApplication.translate("Languages", "German"),
        QCoreApplication.translate("Languages", "Korean"),
        QCoreApplication.translate("Languages", "Japanese"),
    )


class StationField(QComboBox):
    """Editable station with automatic fill (grey italic until the user confirms or types).

    ``candidateAccepted`` is emitted when the user picks a previous station from the list.
    """

    candidateAccepted = Signal(object)  # StationCandidate
    eibiAccepted = Signal(object)  # ui.eibi.EibiItem
    focused = Signal()  # the cursor entered the field: time to refresh the EiBi group

    POPUP_REASONS = (Qt.FocusReason.MouseFocusReason, Qt.FocusReason.TabFocusReason,
                     Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMinimumWidth(320)
        self._auto = False
        self._candidates: list[StationCandidate] = []
        self._eibi: list = []  # EibiItem
        self._eibi_header = ""
        self._rows: list[tuple[str, object]] = []  # ("log", cand) / ("eibi", item) / ("head", None)
        self._filling = False
        self.lineEdit().textEdited.connect(self._user_edited)
        self.activated.connect(self._on_activated)

    # -- automatic value ------------------------------------------------------
    @property
    def is_auto(self) -> bool:
        return self._auto

    def set_auto(self, station: str) -> None:
        """Show an automatic suggestion, unless the user already typed something."""
        if not self._auto and self.text().strip():
            return
        self._set_text(station, auto=True)

    def set_value(self, station: str) -> None:
        self._set_text(station, auto=False)

    def confirm(self) -> None:
        if self._auto:
            self._set_text(self.text(), auto=False)

    def text(self) -> str:
        return self.lineEdit().text()

    def value(self) -> str:
        return self.text().strip() or UNID

    def _set_text(self, text: str, auto: bool) -> None:
        self._filling = True
        self.lineEdit().setText(text)
        self._filling = False
        self._auto = auto
        font = self.lineEdit().font()
        font.setItalic(auto)
        self.lineEdit().setFont(font)
        color = theme.suggestion_color() if auto else ""
        self.lineEdit().setStyleSheet(f"color: {color};" if color else "")

    def _user_edited(self, _text: str) -> None:
        if not self._filling and self._auto:
            self._auto = False
            self._set_text(self.text(), auto=False)

    # -- previous stations ------------------------------------------------------
    def set_candidates(self, candidates: list[StationCandidate]) -> None:
        self._candidates = list(candidates)
        self._rebuild()

    def set_eibi(self, items: list, header: str = "") -> None:
        """EiBi stations on the air (IDEA.md §4.7), shown in their own group below the log's."""
        self._eibi = list(items)
        self._eibi_header = header
        self._rebuild()

    @property
    def eibi_items(self) -> list:
        return list(self._eibi)

    def _add_header(self, text: str) -> None:
        self.addItem(text)
        item = self.model().item(self.count() - 1)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        font = item.font()
        font.setBold(True)
        item.setFont(font)
        self._rows.append(("head", None))

    def _rebuild(self) -> None:
        current = self.text()
        was_auto = self._auto
        self.blockSignals(True)
        self.clear()
        self._rows = []
        if self._candidates and self._eibi:
            self._add_header(self.tr("From your log"))
        for c in self._candidates:
            self.addItem(
                self.tr("{station} — {khz} kHz — {date}").format(
                    station=c.station, khz=format_khz(c.freq_hz), date=c.last_utc.strftime("%Y-%m-%d")
                )
            )
            self._rows.append(("log", c))
        if self._eibi:
            self._add_header(self._eibi_header or "EiBi")
            for e in self._eibi:
                self.addItem(e.text)
                index = self.count() - 1
                self.setItemData(index, e.tooltip, Qt.ItemDataRole.ToolTipRole)
                if not e.certain:
                    self.setItemData(index, self.palette().placeholderText(), Qt.ItemDataRole.ForegroundRole)
                self._rows.append(("eibi", e))
        self.setCurrentIndex(-1)
        self.blockSignals(False)
        self._set_text(current, auto=was_auto)

    def _on_activated(self, index: int) -> None:
        if not 0 <= index < len(self._rows):
            return
        kind, value = self._rows[index]
        if kind == "log":
            self._set_text(value.station, auto=False)
            self.candidateAccepted.emit(value)
        elif kind == "eibi":
            self._set_text(value.station, auto=False)
            self.eibiAccepted.emit(value)

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        if event.reason() in self.POPUP_REASONS:
            self.focused.emit()  # the window refreshes the EiBi group for the current time
            if self._eibi and (self._auto or not self.text().strip()):
                QTimer.singleShot(0, self.showPopup)


class EditableCombo(QComboBox):
    """Editable drop-down whose value is free text (mode, language)."""

    def __init__(self, items: tuple[str, ...] | list[str] = (), parent=None) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.set_items(items)
        self.touched = False
        self.lineEdit().textEdited.connect(lambda _t: setattr(self, "touched", True))
        self.activated.connect(lambda _i: setattr(self, "touched", True))

    def set_items(self, items) -> None:
        current = self.value()
        self.blockSignals(True)
        self.clear()
        self.addItems(list(items))
        self.blockSignals(False)
        self.set_value(current)

    def value(self) -> str:
        return self.lineEdit().text().strip() if self.lineEdit() else ""

    def set_value(self, text: str | None) -> None:
        self.lineEdit().setText(text or "")


class ModeCombo(EditableCombo):
    def __init__(self, parent=None) -> None:
        super().__init__(SWL_MODES, parent)
        self.setMinimumWidth(90)


class SinpoField(QWidget):
    """S I N P digits typed by the listener; O (overall) is always the lowest of the four, computed
    and shown in grey. ⓘ shows the ITU-R table and the S-meter levels for S. Optional."""

    changed = Signal()
    LETTERS = "SINPO"
    O_INDEX = 4

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.boxes: list[QLineEdit] = []
        validator = QRegularExpressionValidator(QRegularExpression("^[1-5]?$"), self)
        for i, letter in enumerate(self.LETTERS):
            col = QVBoxLayout()
            col.setSpacing(0)
            box = QLineEdit()
            box.setValidator(validator)
            box.setMaxLength(1)
            box.setFixedWidth(30)
            box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.setAccessibleName(f"SINPO {letter}")
            box.textEdited.connect(lambda text, i=i: self._typed(i, text))
            legend = QLabel(letter)
            legend.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(box)
            col.addWidget(legend)
            row.addLayout(col)
            self.boxes.append(box)
        overall = self.boxes[self.O_INDEX]
        overall.setReadOnly(True)
        overall.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        overall.setToolTip(self.tr("O (overall) is always the lowest of S, I, N and P; it is filled in automatically."))
        self._style_overall()
        self.info = QToolButton()
        self.info.setText("ⓘ")
        self.info.setAutoRaise(True)
        self.info.setToolTip(self.tr("SINPO code: what each digit means"))
        self.info.clicked.connect(self.show_help)
        row.addWidget(self.info)
        self._suggested_s: int | None = None

    # -- help ---------------------------------------------------------------------------
    def help_html(self) -> str:
        """ITU-R SINPO table (as in Wikipedia's "SINPO code") plus the S-meter levels for S."""
        head = [self.tr("Rating"), self.tr("S<br>Signal strength"), self.tr("I<br>Interference"),
                self.tr("N<br>Noise"), self.tr("P<br>Propagation disturbance"), self.tr("O<br>Overall rating")]
        nil, slight, moderate = self.tr("Nil"), self.tr("Slight"), self.tr("Moderate")
        severe, extreme = self.tr("Severe"), self.tr("Extreme")
        rows = [
            ("5", self.tr("Excellent"), nil, nil, nil, self.tr("Excellent")),
            ("4", self.tr("Good"), slight, slight, slight, self.tr("Good")),
            ("3", self.tr("Fair"), moderate, moderate, moderate, self.tr("Fair")),
            ("2", self.tr("Poor"), severe, severe, severe, self.tr("Poor")),
            ("1", self.tr("Barely audible"), extreme, extreme, extreme, self.tr("Unusable")),
        ]
        meter = [("5", "≥ S9+10 dB"), ("4", "S8 … S9+9 dB"), ("3", "S6 … S7"), ("2", "S4 … S5"), ("1", "≤ S3")]
        title = self.tr("ITU-R SINPO code")
        intro = self.tr("I, N and P rate how much each one degrades the signal.")
        overall = self.tr("<b>O</b> is always the lowest of S, I, N and P: SWL Notes fills it in for you.")
        meter_title = self.tr("S from the radio S-meter")
        meter_intro = self.tr("With CAT, S is suggested in grey from the 60 s average:")
        meter_head = [self.tr("S"), self.tr("S-meter (60 s average)")]
        outro = self.tr("The suggestion is used if you leave S empty. SINPO is optional.")

        def table(header: list[str], body: list[tuple[str, ...]]) -> str:
            cells = "".join(f"<th>{h}</th>" for h in header)
            html = f'<table border="1" cellspacing="0" cellpadding="5"><tr>{cells}</tr>'
            for r in body:
                html += "<tr>" + "".join(
                    f'<td align="{"center" if k == 0 else "left"}">{c}</td>' for k, c in enumerate(r)) + "</tr>"
            return html + "</table>"

        return (f"<p><b>{title}</b> — {intro}</p>{table(head, rows)}<p>{overall}</p>"
                f"<p><b>{meter_title}</b> — {meter_intro}</p>{table(meter_head, meter)}<p>{outro}</p>")

    def show_help(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("SINPO")
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(self.help_html())
        box.exec()

    # -- digits -------------------------------------------------------------------------
    def _typed(self, index: int, text: str) -> None:
        if index == 0:
            self._style_s(suggested=False)
        if text and index < self.O_INDEX - 1:
            self.boxes[index + 1].setFocus()
            self.boxes[index + 1].selectAll()
        self._update_overall()
        self.changed.emit()

    def _style_s(self, suggested: bool) -> None:
        self.boxes[0].setStyleSheet(f"color: {theme.suggestion_color()};" if suggested else "")

    def _style_overall(self) -> None:
        self.boxes[self.O_INDEX].setStyleSheet(f"color: {theme.suggestion_color()};")

    def _sinp(self) -> list[str]:
        digits = [b.text() for b in self.boxes[: self.O_INDEX]]
        if not digits[0] and self._suggested_s:
            digits[0] = str(self._suggested_s)  # the meter's suggestion counts until S is typed
        return digits

    def _update_overall(self) -> None:
        digits = self._sinp()
        self.boxes[self.O_INDEX].setText(min(digits) if all(digits) else "")

    def set_suggested_s(self, digit: int | None) -> None:
        """Grey suggestion for S from the S-meter; never overrides a typed digit."""
        self._suggested_s = digit
        self.boxes[0].setPlaceholderText(str(digit) if digit else "")
        self.boxes[0].setToolTip(self.tr("Suggested from the S-meter 60 s average") if digit else "")
        if any(b.text() for b in self.boxes[1: self.O_INDEX]):
            self._update_overall()

    def value(self) -> str | None:
        """``"44343"`` (O = lowest of S I N P), None if empty. Raises ValueError if only partly filled."""
        typed = [b.text() for b in self.boxes[: self.O_INDEX]]
        if not any(typed):
            return None
        digits = self._sinp()
        if not all(digits):
            raise ValueError("incomplete SINPO")
        return "".join(digits) + min(digits)

    def set_value(self, sinpo: str | None) -> None:
        """Show a stored SINPO as it was saved (O included); typing a digit recomputes O."""
        for box, ch in zip(self.boxes, (sinpo or "").ljust(5)):
            box.setText(ch.strip())
        self._style_s(False)

    def setReadOnly(self, ro: bool) -> None:  # noqa: N802 (Qt naming)
        for box in self.boxes[: self.O_INDEX]:
            box.setReadOnly(ro)


class AutoFillTimer(QTimer):
    """Single-shot debounce timer for the station auto-fill (~400 ms after the last change)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSingleShot(True)
        self.setInterval(AUTO_FILL_DELAY_MS)
