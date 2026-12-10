# SPDX-License-Identifier: GPL-3.0-or-later
"""Input fields of a listening: frequency (temporary), station, mode, language and SINPO."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QRegularExpression, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QRegularExpressionValidator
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
from swl_notes.domain.formats import format_khz, parse_khz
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


class FrequencyEntry(QLineEdit):
    """kHz entry. Temporary: phase 4 replaces it with the 7-segment LED display.

    Emits ``frequencyChanged(hz)`` (0 when the text is not a valid frequency).
    """

    frequencyChanged = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setValidator(QRegularExpressionValidator(QRegularExpression(r"^\d{1,7}([.,]\d{0,3})?$"), self))
        self.setPlaceholderText(self.tr("kHz"))
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * 1.8)
        font.setBold(True)
        self.setFont(font)
        self.setMaximumWidth(260)
        self.textChanged.connect(lambda _t: self.frequencyChanged.emit(self.frequency_hz()))

    def frequency_hz(self) -> int:
        try:
            return parse_khz(self.text())
        except ValueError:
            return 0

    def set_frequency_hz(self, hz: int) -> None:
        self.setText(format_khz(hz) if hz else "")


class StationField(QComboBox):
    """Editable station with automatic fill (grey italic until the user confirms or types).

    ``candidateAccepted`` is emitted when the user picks a previous station from the list.
    """

    candidateAccepted = Signal(object)  # StationCandidate

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMinimumWidth(320)
        self._auto = False
        self._candidates: list[StationCandidate] = []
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
        current = self.text()
        was_auto = self._auto
        self._candidates = list(candidates)
        self.blockSignals(True)
        self.clear()
        for c in candidates:
            self.addItem(
                self.tr("{station} — {khz} kHz — {date}").format(
                    station=c.station, khz=format_khz(c.freq_hz), date=c.last_utc.strftime("%Y-%m-%d")
                )
            )
        self.setCurrentIndex(-1)
        self.blockSignals(False)
        self._set_text(current, auto=was_auto)

    def _on_activated(self, index: int) -> None:
        if 0 <= index < len(self._candidates):
            cand = self._candidates[index]
            self._set_text(cand.station, auto=False)
            self.candidateAccepted.emit(cand)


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
    """Five 1–5 digits with an S I N P O legend and an ⓘ help button. Optional."""

    changed = Signal()
    LETTERS = "SINPO"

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
        self.info = QToolButton()
        self.info.setText("ⓘ")
        self.info.setAutoRaise(True)
        self.info.setToolTip(self.help_text())
        self.info.clicked.connect(self._show_help)
        row.addWidget(self.info)
        self._suggested_s: int | None = None

    def help_text(self) -> str:
        return self.tr(
            "S Signal · I Interference · N Noise · P Propagation · O Overall\n"
            "5 = excellent … 1 = unusable. Optional."
        )

    def _show_help(self) -> None:
        QMessageBox.information(self, "SINPO", self.help_text())

    def _typed(self, index: int, text: str) -> None:
        if index == 0:
            self._style_s(suggested=False)
        if text and index < 4:
            self.boxes[index + 1].setFocus()
            self.boxes[index + 1].selectAll()
        self.changed.emit()

    def _style_s(self, suggested: bool) -> None:
        self.boxes[0].setStyleSheet(f"color: {theme.suggestion_color()};" if suggested else "")

    def set_suggested_s(self, digit: int | None) -> None:
        """Grey suggestion for S from the S-meter (phase 4); never overrides a typed digit."""
        self._suggested_s = digit
        if digit and not self.boxes[0].text():
            self.boxes[0].setPlaceholderText(str(digit))

    def value(self) -> str | None:
        """``"44344"``, None if empty. Raises ValueError if only partly filled."""
        digits = [b.text() for b in self.boxes]
        if not any(digits):
            return None
        if not all(digits):
            raise ValueError("incomplete SINPO")
        return "".join(digits)

    def set_value(self, sinpo: str | None) -> None:
        for box, ch in zip(self.boxes, (sinpo or "").ljust(5)):
            box.setText(ch.strip())
        self._style_s(False)

    def setReadOnly(self, ro: bool) -> None:  # noqa: N802 (Qt naming)
        for box in self.boxes:
            box.setReadOnly(ro)


class AutoFillTimer(QTimer):
    """Single-shot debounce timer for the station auto-fill (~400 ms after the last change)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setSingleShot(True)
        self.setInterval(AUTO_FILL_DELAY_MS)
