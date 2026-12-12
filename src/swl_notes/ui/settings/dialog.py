# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings dialog ⚙ (IDEA.md §4.10). Nothing is written until *Save*; *Cancel* drops everything
(the theme preview is reverted too)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QByteArray, QCoreApplication, Qt, QTime, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from swl_notes.audio import pipewire
from swl_notes.domain.dial import DAYS_SETTING as DIAL_DAYS
from swl_notes.export.share import MASTODON_SETTING
from swl_notes.domain.dial import DEFAULT_DAYS as DIAL_DEFAULT_DAYS
from swl_notes.audio.recorder import plan_capture
from swl_notes.db import Store
from swl_notes.ui import theme
from swl_notes.ui.settings.forms import AntennaForm, ListenerForm, LocationForm, RadioForm

LANGUAGES_SETTING = "suggested_languages"
SAMPLE_RATES = (16000, 22050, 24000, 48000)


def gqrx_input_label() -> str:
    return QCoreApplication.translate("AudioTab", "GQRX output (PipeWire)")


@dataclass
class Record:
    id: int | None
    values: dict
    archived: bool = False
    dirty: bool = False


@dataclass
class SettingsResult:
    """What changed, so the main window can refresh only what is needed."""

    region_changed: bool = False
    bands_recalculated: int = 0
    language_changed: bool = False
    radios_changed: set[int] = field(default_factory=set)


class ItemsTab(QWidget):
    """List on the left, form on the right, Add / Duplicate / Archive below the list."""

    def __init__(self, table: str, form, empty_values: dict, parent=None) -> None:
        super().__init__(parent)
        self.table = table
        self.form = form
        self.empty_values = empty_values
        self.records: list[Record] = []
        self.current: Record | None = None
        self._loading = False
        self.list = QListWidget()
        self.add_button = QPushButton(self.tr("＋ Add"))
        self.duplicate_button = QPushButton(self.tr("Duplicate"))
        self.archive_button = QPushButton(self.tr("Archive"))
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        for b in (self.add_button, self.duplicate_button, self.archive_button):
            buttons.addWidget(b)
        lv.addLayout(buttons)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.addWidget(form)
        hv.addStretch(1)
        scroll.setWidget(holder)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(scroll)
        split.setStretchFactor(1, 1)
        split.setSizes([240, 700])
        layout = QHBoxLayout(self)
        layout.addWidget(split)
        self.list.currentRowChanged.connect(self._select)
        self.add_button.clicked.connect(self.add)
        self.duplicate_button.clicked.connect(self.duplicate)
        self.archive_button.clicked.connect(self.toggle_archived)
        form.changed.connect(self._form_changed)

    # -- data --------------------------------------------------------------------------
    def load(self, rows) -> None:
        self.records = [Record(r["id"], {k: r[k] for k in r.keys() if k not in ("id", "archived")},
                               bool(r["archived"])) for r in rows]
        self.records.sort(key=lambda rec: (rec.archived, (rec.values.get("name") or "").lower()))
        self._rebuild(0 if self.records else -1)

    def _rebuild(self, row: int) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for rec in self.records:
            item = QListWidgetItem(self.item_text(rec))
            if rec.archived:
                font = QFont(item.font())
                font.setItalic(True)
                item.setFont(font)
                item.setForeground(self.palette().placeholderText())
            self.list.addItem(item)
        self.list.blockSignals(False)
        self.current = None
        self.list.setCurrentRow(row)
        if row < 0:
            self._select(-1)

    def item_text(self, rec: Record) -> str:
        name = rec.values.get("name") or self.tr("(no name)")
        archived = self.tr("archived")
        return f"{name}   · {archived}" if rec.archived else name

    def _load_form(self, values: dict) -> None:
        self._loading = True
        try:
            self.form.load(values)
        finally:
            self._loading = False

    def _select(self, row: int) -> None:
        self._store_form()
        self.current = self.records[row] if 0 <= row < len(self.records) else None
        self.form.setEnabled(self.current is not None)
        self._load_form(self.current.values if self.current else self.empty_values)
        self.duplicate_button.setEnabled(self.current is not None)
        self.archive_button.setEnabled(self.current is not None)
        if self.current is not None:
            self.archive_button.setText(self.tr("Restore") if self.current.archived else self.tr("Archive"))

    def _store_form(self) -> None:
        if self.current is not None and self.current.dirty:
            self.current.values.update(self.form.values())

    def _form_changed(self) -> None:
        if self.current is None or self._loading:
            return
        self.current.dirty = True
        self.current.values.update(self.form.values())
        item = self.list.item(self.records.index(self.current))
        if item is not None:
            item.setText(self.item_text(self.current))

    def add(self) -> None:
        self._store_form()
        self.records.append(Record(None, dict(self.empty_values), dirty=True))
        self._rebuild(len(self.records) - 1)
        self.form.setFocus()

    def duplicate(self) -> None:
        if self.current is None:
            return
        self._store_form()
        values = dict(self.current.values)
        values["name"] = self.tr("{name} (copy)").format(name=values.get("name") or "")
        self.records.append(Record(None, values, dirty=True))
        self._rebuild(len(self.records) - 1)

    def toggle_archived(self) -> None:
        if self.current is None:
            return
        self._store_form()
        self.current.archived = not self.current.archived
        self.current.dirty = True
        self._rebuild(self.records.index(self.current))

    def problem(self) -> tuple[int, str] | None:
        """First record that cannot be saved: (row, message)."""
        self._store_form()
        for row, rec in enumerate(self.records):
            if not rec.dirty:
                continue
            self._load_form(rec.values)
            message = self.form.problem()
            if message:
                self.list.setCurrentRow(row)
                return row, message
        if self.current is not None:
            self._load_form(self.current.values)
        return None

    def save(self, store: Store) -> set[int]:
        """Write the changed records; returns their ids."""
        self._store_form()
        changed = set()
        for rec in self.records:
            if rec.dirty:
                rec.id = store.save_item(self.table, rec.id, {**rec.values, "archived": int(rec.archived)})
                rec.dirty = False
                changed.add(rec.id)
        return changed


class RadiosTab(ItemsTab):
    def item_text(self, rec: Record) -> str:
        text = super().item_text(rec)
        if rec.archived:
            return text
        kind = "CAT" if rec.values.get("has_cat") else self.tr("manual")
        return f"{text}   · {kind}"


# -- audio -------------------------------------------------------------------------------
class LevelMeter(QProgressBar):
    """Test VU meter for the selected input (peak of each block, in dBFS mapped to 0…100)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setRange(0, 100)
        self.setTextVisible(False)
        self.setMaximumHeight(12)
        self.source: QAudioSource | None = None
        self.io = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._read)

    @property
    def running(self) -> bool:
        return self.source is not None

    def start(self, device) -> None:
        self.stop()
        fmt = QAudioFormat()
        fmt.setSampleRate(48000)
        fmt.setChannelCount(1 if device.maximumChannelCount() == 1 else 2)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.source = QAudioSource(device, fmt, self)
        self.io = self.source.start()
        self.timer.start(60)

    def stop(self) -> None:
        self.timer.stop()
        if self.source is not None:
            self.source.stop()
            self.source.deleteLater()
        self.source = self.io = None
        self.setValue(0)

    def _read(self) -> None:
        if self.io is None:
            return
        data: QByteArray = self.io.readAll()
        if not data.size():
            return
        import math

        import numpy as np

        samples = np.frombuffer(bytes(data), dtype="<i2")
        peak = int(np.abs(samples.astype(np.int32)).max()) if samples.size else 0
        dbfs = 20 * math.log10(peak / 32768) if peak else -90.0
        self.setValue(int(max(0.0, min(100.0, (dbfs + 60) / 60 * 100))))


class AudioTab(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)
        self.input = QComboBox()
        self.output = QComboBox()
        self.input.addItem(self.tr("System default"), "")
        for dev in QMediaDevices.audioInputs():
            self.input.addItem(dev.description(), bytes(dev.id()).decode(errors="replace"))
        if pipewire.available():
            self.input.addItem(gqrx_input_label(), pipewire.PipeWireStream(pipewire.GQRX_NODE).id)
        self.output.addItem(self.tr("System default"), "")
        for dev in QMediaDevices.audioOutputs():
            self.output.addItem(dev.description(), bytes(dev.id()).decode(errors="replace"))
        self.test_button = QPushButton(self.tr("Test"))
        self.test_button.setCheckable(True)
        self.meter = LevelMeter()
        meter_row = QHBoxLayout()
        meter_row.addWidget(self.test_button)
        meter_row.addWidget(self.meter, 1)
        self.capture_note = QLabel()
        self.capture_note.setEnabled(False)
        self.capture_note.setWordWrap(True)
        self.max_duration = QTimeEdit()
        # "2:00" alone could read as two hours: show the unit ("2:00 min").
        unit = self.tr("min")
        self.max_duration.setDisplayFormat(f"m:ss '{unit}'")
        self.max_duration.setMinimumTime(QTime.fromMSecsSinceStartOfDay(10_000))
        self.max_duration.setMaximumTime(QTime.fromMSecsSinceStartOfDay(59 * 60_000 + 59_000))
        self.rate = QComboBox()
        for rate in SAMPLE_RATES:
            self.rate.addItem(f"{rate / 1000:g} kHz", rate)
        form.addRow(self.tr("Recording device"), self.input)
        form.addRow("", meter_row)
        form.addRow("", self.capture_note)
        form.addRow(self.tr("Playback device"), self.output)
        form.addRow(self.tr("Maximum recording length"), self.max_duration)
        form.addRow(self.tr("Sample rate"), self.rate)
        self.normalize = QCheckBox(self.tr("Normalize recordings to −1 dBFS"))
        self.normalize.setToolTip(self.tr(
            "When a recording stops, its volume is scaled so the loudest peak sits at −1 dB "
            "below full scale (0 dB). Quiet recordings get louder; it does not compress."))
        form.addRow("", self.normalize)
        self.input.currentIndexChanged.connect(self._input_changed)
        self.rate.currentIndexChanged.connect(self._update_note)
        self.test_button.toggled.connect(self._toggle_test)

    def device(self):
        wanted = self.input.currentData()
        for dev in QMediaDevices.audioInputs():
            if bytes(dev.id()).decode(errors="replace") == wanted:
                return dev
        return QMediaDevices.defaultAudioInput()

    def _input_changed(self) -> None:
        stream = pipewire.stream_from_id(self.input.currentData() or "")
        if stream is not None:
            self.test_button.setChecked(False)
        self.test_button.setEnabled(stream is None)
        if self.meter.running:
            self.meter.start(self.device())
        self._update_note()

    def _update_note(self) -> None:
        stream = pipewire.stream_from_id(self.input.currentData() or "")
        if stream is not None:
            self.capture_note.setText(self.tr(
                "Records only {program}'s own output through PipeWire (no other desktop sounds), "
                "mono at {rate} kHz. {program} must be playing audio.").format(
                program=stream.node, rate=f"{self.rate.currentData() / 1000:g}"))
            return
        dev = self.device()
        if dev.isNull():
            self.capture_note.setText(self.tr("No recording device found."))
            return
        try:
            plan = plan_capture(dev, target=self.rate.currentData())
        except RuntimeError:
            self.capture_note.setText(self.tr("This device cannot record at {rate} kHz.").format(
                rate=f"{self.rate.currentData() / 1000:g}"))
            return
        if not plan.decimated:
            self.capture_note.setText(self.tr("This device records at {rate} kHz directly.").format(
                rate=f"{plan.rate / 1000:g}"))
        else:
            self.capture_note.setText(self.tr("This device records at {src} kHz; it is reduced to {dst} kHz.").format(
                src=f"{plan.rate / 1000:g}", dst=f"{self.rate.currentData() / 1000:g}"))

    def _toggle_test(self, on: bool) -> None:
        if on:
            self.meter.start(self.device())
        else:
            self.meter.stop()

    def load(self, store: Store) -> None:
        for combo, key in ((self.input, "audio_input"), (self.output, "audio_output")):
            index = combo.findData(store.get_setting(key, "") or "")
            combo.setCurrentIndex(max(0, index))
        seconds = store.get_int_setting("rec_max_seconds", 120)
        self.max_duration.setTime(QTime.fromMSecsSinceStartOfDay(seconds * 1000))
        index = self.rate.findData(store.get_int_setting("rec_sample_rate", 24000))
        self.rate.setCurrentIndex(index if index >= 0 else self.rate.findData(24000))
        self.normalize.setChecked(store.get_setting("rec_normalize", "0") == "1")
        self._input_changed()

    def save(self, store: Store) -> None:
        store.set_setting("audio_input", self.input.currentData() or "")
        store.set_setting("audio_output", self.output.currentData() or "")
        store.set_setting("rec_max_seconds", str(self.max_duration.time().msecsSinceStartOfDay() // 1000))
        store.set_setting("rec_sample_rate", str(self.rate.currentData()))
        store.set_setting("rec_normalize", "1" if self.normalize.isChecked() else "0")

    def stop(self) -> None:
        self.test_button.setChecked(False)
        self.meter.stop()


# -- general -----------------------------------------------------------------------------
class GeneralTab(QWidget):
    def __init__(self, data_dir: Path, default_languages: tuple[str, ...], parent=None) -> None:
        super().__init__(parent)
        self.default_languages = default_languages
        form = QFormLayout(self)
        self.theme = QComboBox()
        self.theme.addItem(self.tr("Follow the system"), theme.THEME_SYSTEM)
        self.theme.addItem(self.tr("Light"), theme.THEME_LIGHT)
        self.theme.addItem(self.tr("Dark"), theme.THEME_DARK)
        self.tolerance = QSpinBox()
        self.tolerance.setRange(1, 50)
        self.tolerance.setPrefix("± ")
        self.tolerance.setSuffix(" kHz")
        self.tolerance.setToolTip(self.tr("Previous stations within this distance are suggested."))
        self.gap = QSpinBox()
        self.gap.setRange(5, 600)
        self.gap.setSingleStep(5)
        self.gap.setSuffix(" min")
        self.gap.setToolTip(self.tr("A listening saved after this pause starts a new session."))
        self.dial_days = QSpinBox()
        self.dial_days.setRange(1, 365)
        self.dial_days.setSuffix(self.tr(" days"))
        self.dial_days.setToolTip(self.tr(
            "The band dial shows in cyan the stations of older sessions logged in these last days within an "
            "hour of the current time; the active session's stations are green."))
        self.mastodon = QLineEdit()
        self.mastodon.setPlaceholderText("mastodon.social")
        self.mastodon.setToolTip(self.tr("Server of your Mastodon account, for the Mastodon share button."))
        self.languages = QPlainTextEdit()
        self.languages.setPlaceholderText(self.tr("One per line"))
        self.languages.setMaximumHeight(160)
        self.languages.setToolTip(self.tr("Shown in the Language list after the ones you have already used."))
        folder = QHBoxLayout()
        self.folder_label = QLabel(str(data_dir))
        self.folder_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        open_folder = QPushButton(self.tr("Open folder"))
        open_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(data_dir))))
        folder.addWidget(self.folder_label, 1)
        folder.addWidget(open_folder)
        folder_note = QLabel(self.tr("Another folder can be used with --data-dir or SWL_NOTES_DIR."))
        folder_note.setEnabled(False)
        self.backup = QPushButton(self.tr("Back up to .zip…"))
        self.backup.setToolTip(self.tr("The database (a consistent copy, even with the app open), the "
                                       "attachments and the dictionary in one .zip."))
        form.addRow(self.tr("Appearance"), self.theme)
        form.addRow(self.tr("Station tolerance"), self.tolerance)
        form.addRow(self.tr("Maximum pause within a session"), self.gap)
        form.addRow(self.tr("Band dial history"), self.dial_days)
        form.addRow(self.tr("Suggested languages"), self.languages)
        form.addRow(self.tr("Mastodon server"), self.mastodon)
        form.addRow(self.tr("Data folder"), folder)
        form.addRow("", folder_note)
        form.addRow("", self.backup)
        # EiBi schedules (IDEA.md §5.5)
        self.eibi_auto = QCheckBox(self.tr("Download automatically"))
        self.eibi_auto.setToolTip(self.tr(
            "At start, at most once a day, the season's list is fetched from eibispace.de "
            "(a plain download; nothing about you is sent)."))
        self.eibi_status = QLabel()
        self.eibi_status.setWordWrap(True)
        self.eibi_status.setEnabled(False)
        self.eibi_update = QPushButton(self.tr("Update now"))
        self.eibi_update.clicked.connect(self._eibi_update_now)
        eibi_row = QHBoxLayout()
        eibi_row.addWidget(self.eibi_auto)
        eibi_row.addStretch(1)
        eibi_row.addWidget(self.eibi_update)
        form.addRow(self.tr("EiBi schedules"), eibi_row)
        form.addRow("", self.eibi_status)
        self.eibi = None
        self.theme.currentIndexChanged.connect(lambda: theme.apply_theme(self.theme.currentData()))

    def set_eibi(self, service) -> None:
        self.eibi = service
        self.eibi_update.setEnabled(service is not None)
        if service is not None:
            service.updated.connect(self._eibi_done)
            service.busyChanged.connect(lambda busy: self.eibi_update.setEnabled(not busy))
        self._show_eibi_status()

    def _show_eibi_status(self) -> None:
        self.eibi_status.setText(self.eibi.status() if self.eibi else "")

    def _eibi_update_now(self) -> None:
        from datetime import UTC, datetime

        self.eibi_status.setText(self.tr("Checking eibispace.de…"))
        self.eibi.start_update(datetime.now(UTC), force=True)

    def _eibi_done(self, result) -> None:
        self._show_eibi_status()
        if result.error:
            self.eibi_status.setText(self.eibi_status.text() + "\n" + self.tr("Could not update: {error}").format(
                error=result.error))
        elif result.checked and not result.changed:
            self.eibi_status.setText(self.eibi_status.text() + "\n" + self.tr("Already up to date."))

    def load(self, store: Store) -> None:
        self.eibi_auto.setChecked(store.get_setting("eibi_auto", "1") != "0")
        self.theme.blockSignals(True)
        self.theme.setCurrentIndex(max(0, self.theme.findData(store.get_setting("theme", theme.THEME_SYSTEM))))
        self.theme.blockSignals(False)
        self.tolerance.setValue(store.get_int_setting("station_tolerance_khz", 5))
        self.gap.setValue(store.get_int_setting("session_gap_minutes", 30))
        self.dial_days.setValue(store.get_int_setting(DIAL_DAYS, DIAL_DEFAULT_DAYS))
        self.mastodon.setText(store.get_setting(MASTODON_SETTING, ""))
        self.languages.setPlainText("\n".join(suggested_languages(store, self.default_languages)))

    def save(self, store: Store) -> None:
        store.set_setting("eibi_auto", "1" if self.eibi_auto.isChecked() else "0")
        store.set_setting("theme", self.theme.currentData())
        store.set_setting("station_tolerance_khz", str(self.tolerance.value()))
        store.set_setting("session_gap_minutes", str(self.gap.value()))
        store.set_setting(DIAL_DAYS, str(self.dial_days.value()))
        store.set_setting(MASTODON_SETTING, self.mastodon.text().strip())
        lines = [ln.strip() for ln in self.languages.toPlainText().splitlines() if ln.strip()]
        lines = list(dict.fromkeys(lines))
        if tuple(lines) == tuple(self.default_languages):
            store.set_setting(LANGUAGES_SETTING, "")  # keep following the interface language
        else:
            store.set_setting(LANGUAGES_SETTING, "\n".join(lines))


def suggested_languages(store: Store, defaults: tuple[str, ...]) -> tuple[str, ...]:
    """The user's list from ⚙ → General, or the built-in list in the interface language."""
    stored = store.get_setting(LANGUAGES_SETTING, "") or ""
    lines = tuple(ln.strip() for ln in stored.splitlines() if ln.strip())
    return lines or defaults


# -- dialog ------------------------------------------------------------------------------
class SettingsDialog(QDialog):
    applied = Signal(object)  # SettingsResult

    TAB_LISTENER, TAB_LOCATIONS, TAB_RADIOS, TAB_ANTENNAS, TAB_AUDIO, TAB_GENERAL = range(6)

    def __init__(self, store: Store, data_dir: Path, languages: list[str], default_languages: tuple[str, ...],
                 parent=None, eibi=None) -> None:
        super().__init__(parent)
        self.store = store
        self.eibi = eibi
        self.setWindowTitle(self.tr("Settings — SWL Notes"))
        self.resize(1000, 720)
        self.initial_theme = store.get_setting("theme", theme.THEME_SYSTEM)
        self.listener = ListenerForm(languages)
        self.locations = ItemsTab("location", LocationForm(), {"name": "", "country": "", "province": "",
                                                               "city": "", "grid_locator": None})
        self.radio_form = RadioForm()
        self.radios = RadiosTab("radio", self.radio_form, self.radio_form.values() | {"name": ""})
        self.antennas = ItemsTab("antenna", AntennaForm(), {"name": "", "notes": ""})
        self.audio = AudioTab()
        self.general = GeneralTab(data_dir, default_languages)
        self.general.backup.clicked.connect(lambda: self.back_up(data_dir))
        self.general.set_eibi(eibi)
        listener_page = QWidget()
        lp = QVBoxLayout(listener_page)
        lp.addWidget(self.listener)
        lp.addStretch(1)
        self.tabs = QTabWidget()
        self.tabs.addTab(listener_page, self.tr("Listener"))
        self.tabs.addTab(self.locations, self.tr("Listening profiles"))
        self.tabs.addTab(self.radios, self.tr("Radios"))
        self.tabs.addTab(self.antennas, self.tr("Antennas"))
        self.tabs.addTab(self.audio, self.tr("Audio"))
        self.tabs.addTab(self.general, self.tr("General"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addWidget(buttons)
        self.load()

    def back_up(self, data_dir: Path) -> None:
        from datetime import UTC, datetime

        from swl_notes.ui.export_dialog import run_backup

        run_backup(self, self.store, data_dir, datetime.now(UTC))

    def load(self) -> None:
        op = self.store.get_operator()
        self.listener.load({k: op[k] for k in op.keys()})
        self.locations.load(self.store.list_items("location", include_archived=True))
        self.radios.load(self.store.list_items("radio", include_archived=True))
        self.antennas.load(self.store.list_items("antenna", include_archived=True))
        self.audio.load(self.store)
        self.general.load(self.store)

    def problem(self) -> tuple[int, str] | None:
        for index, tab in ((self.TAB_LOCATIONS, self.locations), (self.TAB_RADIOS, self.radios),
                           (self.TAB_ANTENNAS, self.antennas)):
            found = tab.problem()
            if found:
                return index, found[1]
        return None

    def save(self) -> None:
        found = self.problem()
        if found:
            self.tabs.setCurrentIndex(found[0])
            QMessageBox.warning(self, self.windowTitle(), found[1])
            return
        result = SettingsResult()
        op = self.store.get_operator()
        values = self.listener.values()
        region = values.pop("itu_region")
        result.language_changed = values["ui_language"] != op["ui_language"]
        with self.store.transaction():
            self.store.update_operator(**values)
            self.locations.save(self.store)
            result.radios_changed = self.radios.save(self.store)
            self.antennas.save(self.store)
            self.audio.save(self.store)
            self.general.save(self.store)
            if region != self.store.itu_region:
                result.region_changed = True
                result.bands_recalculated = self.store.set_itu_region(region)
        self.initial_theme = self.general.theme.currentData()
        self.audio.stop()
        self.radio_form.wait_for_test()
        self.applied.emit(result)
        self.accept()

    def reject(self) -> None:
        theme.apply_theme(self.initial_theme)
        self.audio.stop()
        self.radio_form.wait_for_test()
        super().reject()
