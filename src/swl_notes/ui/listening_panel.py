# SPDX-License-Identifier: GPL-3.0-or-later
"""Right-hand panel: mode strip, equipment, frequency and the listening's data (IDEA.md §4.2, §4.3)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from swl_notes.db.store import Attachment, Listening, StationCandidate
from swl_notes.domain.attachments import PendingFile
from swl_notes.domain.bands import BandChoice, band_columns, band_for
from swl_notes.domain.smeter import Levels, suggested_sinpo_s
from swl_notes.ui import theme
from swl_notes.ui.fields import (
    AutoFillTimer,
    EditableCombo,
    ModeCombo,
    SinpoField,
    StationField,
)
from swl_notes.ui.spell import SpellChecker, SpellTextEdit
from swl_notes.ui.widgets.attachments import AttachmentEntry, AttachmentsArea, TransportButton, has_attachable
from swl_notes.ui.widgets.band_dial import BandDial
from swl_notes.ui.widgets.band_picker import BandPicker
from swl_notes.ui.widgets.frequency_display import FrequencyDisplay
from swl_notes.ui.widgets.smeter import SMeter

NEW, VIEWING, EDITING = "new", "viewing", "editing"


class ModeStrip(QFrame):
    editClicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("modeStrip")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 6, 6)
        self.dot = QLabel("●")
        self.title = QLabel()
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        self.info = QLabel()
        self.dirty = QLabel("●")
        self.dirty.setToolTip(self.tr("Unsaved changes"))
        self.dirty.hide()
        self.edit_button = QPushButton(self.tr("✎ Edit"))
        self.edit_button.setToolTip(self.tr("Edit this listening (Ctrl+E, F2)"))
        self.edit_button.clicked.connect(self.editClicked)
        for w in (self.dot, self.title, self.info, self.dirty):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.edit_button)

    def set_state(self, mode: str, title: str, info: str, dirty: bool, closing: bool = False) -> None:
        colors = theme.strip_colors("closing" if closing and mode == NEW else mode)
        self.setStyleSheet(
            f"#modeStrip {{ background: {colors.background}; border-left: 4px solid {colors.border}; }}"
            f"#modeStrip QLabel {{ color: {colors.text}; }}"
        )
        self.dot.setStyleSheet(f"color: {colors.border};")
        self.title.setText(title)
        self.info.setText(info)
        self.dirty.setVisible(dirty)
        self.edit_button.setEnabled(mode == VIEWING)


class BandBox(QLabel):
    """The band badge of the display: any click (left or right) opens the band list."""

    clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.setToolTip(self.tr("Bands: click to choose one (Ctrl+B)"))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            self.clicked.emit()
            event.accept()
        else:
            super().mousePressEvent(event)


class EquipmentCombo(QComboBox):
    """Drop-down of locations / radios / antennas; item data is the id (None = not set)."""

    def set_items(self, rows, none_text: str) -> None:
        current = self.current_id()
        self.blockSignals(True)
        self.clear()
        self.addItem(none_text, None)
        for row in rows:
            self.addItem(row["name"], row["id"])
        self.blockSignals(False)
        self.set_current_id(current)

    def current_id(self) -> int | None:
        return self.currentData()

    def set_current_id(self, item_id: int | None, fallback_name: str | None = None) -> None:
        index = self.findData(item_id)
        if index < 0 and item_id is not None and fallback_name:  # archived item of an old listening
            self.addItem(fallback_name, item_id)
            index = self.count() - 1
        self.setCurrentIndex(max(index, 0))


class ListeningPanel(QWidget):
    changed = Signal()  # any user edit
    frequencyChanged = Signal(int)
    autoFillDue = Signal(int)  # frequency (Hz) settled ~400 ms
    candidateAccepted = Signal(object)  # StationCandidate
    stationFocused = Signal()
    saveRequested = Signal()
    discardRequested = Signal()
    searchRequested = Signal()  # Search for it (IDEA.md §4.3)
    editRequested = Signal()
    equipmentChanged = Signal()
    catClicked = Signal()
    audioChanged = Signal()
    imagesOffered = Signal(object)  # QMimeData dropped or pasted on the panel
    modeChosen = Signal(str)  # the user picked or typed a mode (to send to the radio)

    def __init__(self, checker: SpellChecker, parent=None) -> None:
        super().__init__(parent)
        self.mode = NEW
        self.source: Listening | None = None  # listening shown in Viewing / Editing
        self.dirty = False
        self._loading = False
        self.region = "extended"

        self.strip = ModeStrip()
        self.strip.editClicked.connect(self.editRequested)

        # Equipment row
        self.location = EquipmentCombo()
        self.radio = EquipmentCombo()
        self.antenna = EquipmentCombo()
        self.audio = QComboBox()
        self.audio.setToolTip(self.tr("Audio input for recordings (⚙ → Audio has the test meter)"))
        self.audio.activated.connect(lambda _i: self.audioChanged.emit())
        self.cat = QToolButton()
        self.cat.setObjectName("catIndicator")
        self.cat.setAutoRaise(True)
        self.cat.setText(self.tr("● CAT"))
        self.cat.clicked.connect(self.catClicked)
        self.set_cat_state("off")
        equipment = QHBoxLayout()
        for text, widget in ((self.tr("Location"), self.location), (self.tr("Radio"), self.radio),
                             (self.tr("Antenna"), self.antenna), (self.tr("Audio rec"), self.audio)):
            label = QLabel(text)
            label.setBuddy(widget)
            equipment.addWidget(label)
            equipment.addWidget(widget, 1)
        equipment.addWidget(self.cat)
        for combo in (self.location, self.radio, self.antenna):
            combo.activated.connect(lambda _i: self.equipmentChanged.emit())

        # LED display with band and mode on its right, S-meter below.
        self.freq = FrequencyDisplay()
        self.band_label = BandBox()
        self.band_label.clicked.connect(self.open_band_picker)
        self.band_picker: BandPicker | None = None
        self.mode_badge = QLabel()
        led_panel = QFrame()
        led_panel.setObjectName("ledPanel")
        led_panel.setLayoutDirection(Qt.LayoutDirection.LeftToRight)  # digits and scale, also in Arabic and Urdu
        led_panel.setStyleSheet(
            "#ledPanel { background: #050805; border-radius: 6px; }"
            "#ledPanel QLabel { color: #3dff5a; border: 1px solid #1f5a2a; border-radius: 3px;"
            " padding: 2px 6px; font-family: monospace; font-weight: bold; }"
        )
        for badge in (self.band_label, self.mode_badge):
            badge.setMinimumWidth(64)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badges = QVBoxLayout()
        badges.addStretch(1)
        badges.addWidget(self.band_label)
        badges.addWidget(self.mode_badge)
        badges.addStretch(1)
        self.smeter = SMeter()  # IDEA.md §4.6: the needle meter, left of the digits
        led_row = QHBoxLayout(led_panel)
        led_row.setContentsMargins(4, 4, 10, 4)
        led_row.addWidget(self.smeter)
        led_row.addWidget(self.freq)
        led_row.addStretch(1)
        led_row.addLayout(badges)
        self.freq.setFixedHeight(72)
        self.freq.setFixedWidth(self.freq.content_width())  # no empty margins around the digits
        self.record_button = TransportButton("record")
        self.play_button = TransportButton("play")
        display_row = QHBoxLayout()
        display_row.addWidget(led_panel, 1)
        display_row.addWidget(self.record_button)
        display_row.addWidget(self.play_button)
        freq_row = QVBoxLayout()
        self.dial = BandDial()  # IDEA.md §4.3: above the LED display
        self.dial.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        freq_row.addWidget(self.dial)
        freq_row.addLayout(display_row)
        self.smeter.levelsChanged.connect(self._on_levels)

        # Listening data
        self.station = StationField()
        self.station_hint = QLabel()
        self.station_hint.setEnabled(False)
        station_row = QHBoxLayout()
        station_row.addWidget(self.station, 1)
        station_row.addWidget(self.station_hint)
        self.modulation = ModeCombo()
        self.language = EditableCombo()
        self.language.setMinimumWidth(180)
        self.sinpo = SinpoField()
        attachments = AttachmentsArea()
        self.attachments = attachments
        details = QHBoxLayout()
        details.addWidget(self.modulation)
        details.addWidget(self.language)
        details.addSpacing(20)
        sinpo_label = QLabel("SINPO")
        sinpo_label.setBuddy(self.sinpo.boxes[0])
        details.addWidget(sinpo_label)
        details.addWidget(self.sinpo)
        details.addSpacing(12)
        details.addWidget(attachments.record_button)  # Ctrl+R records a clip (IDEA.md §4.10)
        # Search for it (IDEA.md §4.3): a web search for what is on this frequency, band, mode, language.
        self.search_button = QPushButton(self.tr("🔎 Search for it"))
        self.search_button.setToolTip(self.tr("Search the web (Google) for a radio station on this frequency, "
                                              "with the band, the mode, the language if set, day or night "
                                              "and the location's city and country."))
        self.search_button.clicked.connect(self.searchRequested)
        details.addWidget(self.search_button)
        height = max(attachments.record_button.sizeHint().height(), self.search_button.sizeHint().height())
        for button in (attachments.record_button, self.search_button):
            button.setFixedHeight(height)  # one height for both, whatever their emoji
        details.addStretch(1)
        # Listened time (IDEA.md §4.3): live since tuning in; the stored one when a listening is loaded.
        self.listened = QLabel()
        self.listened.setAccessibleName(self.tr("Listened time"))
        details.addWidget(self.listened)
        self.comments = SpellTextEdit(checker)
        self.comments.setPlaceholderText(self.tr("Comments… (Enter = new line, Ctrl+Enter = save)"))
        self.comments.submitted.connect(self.saveRequested)

        # Station, Mode · Language and Comments share the label column; the comments block and the
        # attachments block (list + side buttons) split the free height in half.
        form = QGridLayout()
        form.setColumnStretch(1, 1)
        rows = ((self.tr("Station"), station_row, self.station),
                (self.tr("Mode · Language"), details, self.modulation),
                (self.tr("Comments"), self.comments, self.comments))
        for row, (text, field, buddy) in enumerate(rows):
            label = QLabel(text)
            label.setBuddy(buddy)
            top = field is self.comments
            label.setAlignment(Qt.AlignmentFlag.AlignLeft
                               | (Qt.AlignmentFlag.AlignTop if top else Qt.AlignmentFlag.AlignVCenter))
            if top:
                label.setContentsMargins(0, 4, 0, 0)
            form.addWidget(label, row, 0, Qt.AlignmentFlag.AlignTop if top else Qt.AlignmentFlag.AlignVCenter)
            if isinstance(field, QWidget):
                form.addWidget(field, row, 1)
            else:
                form.addLayout(field, row, 1)
        form.addWidget(attachments.title, 3, 0, 1, 2)
        form.addWidget(attachments, 4, 0, 1, 2)
        form.setRowStretch(2, 1)
        form.setRowStretch(4, 1)

        self.pending: list[PendingFile] = []  # new attachments, saved with the listening
        self.saved: list[Attachment] = []  # attachments of the loaded listening
        self.comments.imageReceived.connect(self.imagesOffered)
        attachments.list.imagesDropped.connect(self.imagesOffered)
        self.setAcceptDrops(True)

        self.discard_button = QPushButton(self.tr("Discard"))
        self.save_button = QPushButton(self.tr("Save  (Ctrl+Enter)"))
        self.save_button.setDefault(True)
        self.discard_button.clicked.connect(self.discardRequested)
        self.save_button.clicked.connect(self.saveRequested)
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(self.discard_button)
        actions.addWidget(self.save_button)

        layout = QVBoxLayout(self)
        layout.addWidget(self.strip)
        layout.addLayout(equipment)
        layout.addLayout(freq_row)
        layout.addLayout(form, 1)
        layout.addLayout(actions)
        self.comments.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.auto_timer = AutoFillTimer(self)
        self.auto_timer.timeout.connect(lambda: self.autoFillDue.emit(self.freq.frequency_hz()))
        self.freq.frequencyChanged.connect(self._on_frequency)
        self.station.candidateAccepted.connect(self.candidateAccepted)
        self.station.eibiAccepted.connect(self.apply_eibi)
        self.station.focused.connect(self.stationFocused)
        self.modulation.currentTextChanged.connect(lambda t: self.mode_badge.setText(t.strip()))
        self.modulation.activated.connect(lambda _i: self.modeChosen.emit(self.modulation.value()))
        self.modulation.lineEdit().editingFinished.connect(self._mode_typed)
        for signal in (self.freq.edited, self.station.lineEdit().textEdited, self.station.activated,
                       self.modulation.currentTextChanged, self.language.currentTextChanged,
                       self.sinpo.changed, self.comments.textChanged, self.radio.activated,
                       self.antenna.activated):
            signal.connect(self._mark_dirty)

        self.setTabOrder(self.freq, self.station)
        self.setTabOrder(self.station, self.modulation)
        self.setTabOrder(self.modulation, self.language)
        self.setTabOrder(self.language, self.sinpo.boxes[0])
        self.setTabOrder(self.sinpo.boxes[-1], self.comments)
        self.setTabOrder(self.comments, self.save_button)

    # -- state ----------------------------------------------------------------------
    def _mark_dirty(self, *_args) -> None:
        if self._loading:
            return
        if not self.dirty:
            self.dirty = True
            self.changed.emit()

    def _on_frequency(self, hz: int) -> None:
        self.band_label.setText(band_for(hz, self.region).label if hz > 0 else "—")
        if hz > 0:
            band = band_for(hz, self.region)
            self.dial.set_band(band.low_hz, band.high_hz)
        self.dial.set_tuned(hz)
        self.smeter.reset()  # the 60 s average restarts on every frequency change
        self.frequencyChanged.emit(hz)
        if not self._loading:
            self.auto_timer.start()

    # -- band list (IDEA.md §4.4) -----------------------------------------------------
    def open_band_picker(self) -> BandPicker:
        hz = self.freq.frequency_hz()
        current = band_for(hz, self.region).code if hz > 0 else ""
        self.band_picker = BandPicker(band_columns(self.region), current, self.region, self)
        self.band_picker.chosen.connect(self.apply_band)
        self.band_picker.popup_under(self.band_label)
        return self.band_picker

    def apply_band(self, choice: BandChoice) -> None:
        """Tune to the start of the band with its usual mode, as if the user had typed them."""
        self.freq.set_frequency_hz(choice.start_hz, user=True)
        self.modulation.set_value(choice.mode)
        self.modulation.touched = True
        self._mark_dirty()
        self.modeChosen.emit(choice.mode)

    def show_listened(self, seconds: int | None, live: bool) -> None:
        from swl_notes.domain.formats import clock_text, listened_text

        if live:
            self.listened.setText(self.tr("Listened {time}").format(time=clock_text(seconds or 0)))
            self.listened.setToolTip(self.tr(
                "Time since you tuned in to this frequency; it is saved with the listening.\n"
                "Tuning more than the station tolerance away starts it again."))
            self.listened.setEnabled(True)
        else:
            text = listened_text(seconds) if seconds is not None else "—"
            self.listened.setText(self.tr("Listened {time}").format(time=text))
            self.listened.setToolTip(self.tr("Time from tuning in to saving this listening."))
            self.listened.setEnabled(False)

    def _mode_typed(self) -> None:
        if self.modulation.touched and not self._loading:
            self.modeChosen.emit(self.modulation.value())

    # -- CAT --------------------------------------------------------------------------
    CAT_COLORS = {"connected": "#34a853", "connecting": "#f9ab00", "error": "#e53935"}

    def set_cat_state(self, state: str, detail: str = "", radio: str = "") -> None:
        """Indicator: green = connected, amber = connecting, red = error (click retries), grey = no CAT."""
        color = self.CAT_COLORS.get(state)
        self.cat.setEnabled(state != "off")
        self.cat.setStyleSheet(f"#catIndicator {{ color: {color}; font-weight: bold; }}" if color else "")
        self.cat.setCursor(Qt.CursorShape.PointingHandCursor if state == "error" else Qt.CursorShape.ArrowCursor)
        tips = {
            "off": self.tr("This radio has no CAT control."),
            "connecting": self.tr("Connecting to {radio}…"),
            "connected": self.tr("CAT connected to {radio}."),
            "error": self.tr("CAT error with {radio}: {detail}\nRetrying automatically; click to retry now."),
        }
        self.cat.setToolTip(tips.get(state, "").format(radio=radio, detail=detail))

    def apply_radio_frequency(self, hz: int) -> None:
        """Frequency read from the radio: not a user edit (does not mark changes), but auto-fill runs."""
        self.freq.set_frequency_hz(hz)

    def apply_radio_mode(self, mode: str) -> None:
        if mode == self.modulation.value():
            return
        self._loading = True
        try:
            self.modulation.set_value(mode)
        finally:
            self._loading = False

    def _on_levels(self, levels: Levels | None) -> None:
        self.sinpo.set_suggested_s(suggested_sinpo_s(levels.avg) if levels else None)

    def meter_values(self) -> dict:
        """S-meter readings to store with the listening (live meter, new listenings only:
        editing an old listening must not overwrite what was measured back then)."""
        lv = self.smeter.levels() if self.smeter.available and self.mode != EDITING else None
        if lv is None:
            return {}
        return {"s_now_db": round(lv.now, 1), "s_avg_db": round(lv.avg, 1),
                "s_min_db": round(lv.min, 1), "s_peak_db": round(lv.peak, 1)}

    # -- attachments -------------------------------------------------------------------
    def set_audio_inputs(self, devices: list[tuple[str, str]], current: str) -> None:
        """(description, id) pairs; '' = system default."""
        self.audio.blockSignals(True)
        self.audio.clear()
        self.audio.addItem(self.tr("System default"), "")
        for description, dev_id in devices:
            self.audio.addItem(description, dev_id)
        index = self.audio.findData(current)
        self.audio.setCurrentIndex(max(0, index))
        self.audio.blockSignals(False)

    def entries(self, data_dir: Path) -> list[AttachmentEntry]:
        entries: list[AttachmentEntry] = []
        counts = {"audio": 0, "image": 0, "file": 0}
        for att in self.saved:
            counts[att.kind] += 1
            entries.append(AttachmentEntry(att.kind, Path(data_dir) / att.rel_path, att.created_utc, att.duration_s,
                                           att.label, counts[att.kind], attachment=att))
        for f in self.pending:
            counts[f.kind] += 1
            entries.append(AttachmentEntry(f.kind, f.path, f.created_utc, f.duration_s, f.label, counts[f.kind],
                                           pending=f))
        return entries

    def show_attachments(self, data_dir: Path) -> None:
        self.attachments.set_entries(self.entries(data_dir))

    def add_pending(self, files: list[PendingFile], data_dir: Path) -> None:
        self.pending.extend(files)
        self.show_attachments(data_dir)
        self._mark_dirty()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if has_attachable(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event) -> None:  # noqa: N802
        if has_attachable(event.mimeData()):
            self.imagesOffered.emit(event.mimeData())
            event.acceptProposedAction()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        session_fields = mode != VIEWING
        self.location.setEnabled(mode == NEW)
        self.radio.setEnabled(session_fields)
        self.antenna.setEnabled(session_fields)
        self.discard_button.setText(self.tr("Cancel  (Esc)") if mode == EDITING else self.tr("Discard"))

    def values(self) -> dict:
        """Fields to store. Raises ValueError for an invalid SINPO."""
        return {
            "station": self.station.value(),
            "mode": self.modulation.value(),
            "language": self.language.value(),
            "sinpo": self.sinpo.value(),
            "comments": self.comments.toPlainText().rstrip(),
            "radio_id": self.radio.current_id(),
            "antenna_id": self.antenna.current_id(),
            **self.meter_values(),
        }

    def load(self, lst: Listening, radio_name: str | None = None, antenna_name: str | None = None,
             location_id: int | None = None, location_name: str | None = None) -> None:
        self._loading = True
        try:
            self.source = lst
            self.freq.set_frequency_hz(lst.freq_hz)
            self.station.set_candidates([])
            self.station.set_value(lst.station)
            self.modulation.set_value(lst.mode)
            self.language.set_value(lst.language)
            self.sinpo.set_value(lst.sinpo)
            self.comments.setPlainText(lst.comments)
            self.radio.set_current_id(lst.radio_id, radio_name)
            self.antenna.set_current_id(lst.antenna_id, antenna_name)
            self.location.set_current_id(location_id, location_name)
            self.modulation.touched = self.language.touched = True
            self.pending = []
        finally:
            self._loading = False
        self.auto_timer.stop()
        self.dirty = False

    def clear_for_new(self, keep_frequency: bool = True) -> None:
        """Fresh *New listening*: keep frequency and mode (the radio is still tuned there)."""
        self._loading = True
        try:
            self.source = None
            if not keep_frequency:
                self.freq.clear()
            self.station.set_candidates([])
            self.station.set_value("")
            self.language.set_value("")
            self.sinpo.set_value(None)
            self.comments.clear()
            self.modulation.touched = self.language.touched = False
            self.pending = []
            self.saved = []
        finally:
            self._loading = False
        self.dirty = False
        if self.freq.frequency_hz():
            self.auto_timer.start()

    def apply_candidate(self, cand: StationCandidate) -> None:
        """Accepting a previous station also suggests its mode and language if untouched."""
        self._loading = True
        try:
            if not self.modulation.touched and cand.mode:
                self.modulation.set_value(cand.mode)
            if not self.language.touched and cand.language:
                self.language.set_value(cand.language)
        finally:
            self._loading = False

    def apply_eibi(self, item) -> None:
        """An EiBi station chosen: suggest its language and (when EiBi says) its mode, if untouched."""
        self._loading = True
        try:
            if not self.language.touched and item.language:
                self.language.set_value(item.language)
            if not self.modulation.touched and item.mode:
                self.modulation.set_value(item.mode)
        finally:
            self._loading = False
        self._mark_dirty()

    def suggest_mode(self, mode: str | None) -> None:
        """Without CAT: last mode used in the band, unless the user already chose one."""
        if mode and not self.modulation.touched:
            self._loading = True
            try:
                self.modulation.set_value(mode)
            finally:
                self._loading = False
