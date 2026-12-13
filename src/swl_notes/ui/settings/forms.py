# SPDX-License-Identifier: GPL-3.0-or-later
"""Forms shared by the settings dialog and the first-run wizard (IDEA.md §4.10).

Each form has ``load(values)``, ``values() -> dict`` (columns of its table) and
``problem() -> str | None`` (a message when the data cannot be saved).
"""

from __future__ import annotations

import math
import re
import time

from PySide6.QtCore import QLocale, QRegularExpression, Qt, QThread, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from swl_notes.cat.client import RigError
from swl_notes.cat.config import PROTOCOL_GQRX, PROTOCOL_RIGCTLD, CatBackend, RadioCatConfig, cat_config_from_row
from swl_notes.cat.controller import make_client
from swl_notes.cat.gqrx import DEFAULT_PORT as GQRX_PORT
from swl_notes.cat.gqrx import DEFAULT_S9_DBFS, GqrxClient
from swl_notes.cat.hamlib_models import hamlib_models, serial_ports
from swl_notes.cat.levels import format_s_meter
from swl_notes.cat.managed import RigctldProcess
from swl_notes.cat.modes import normalize_mode
from swl_notes.domain.bands import EXTENDED, REGIONS
from swl_notes.domain.formats import format_khz
from swl_notes.export.report import QSL_ADDRESS_LINES, qsl_address_lines

GRID_RE = re.compile(r"^[A-Ra-r]{2}[0-9]{2}([A-Xa-x]{2})?$")
BAUDS = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)

RADIO_DEFAULTS = {
    "name": "", "has_cat": 0, "cat_backend": "managed", "hamlib_model": None, "serial_port": None,
    "baud": None, "data_bits": None, "stop_bits": None, "parity": None, "handshake": None, "civ_address": None,
    "rigctld_host": "127.0.0.1", "rigctld_port": 4532, "poll_freq_ms": 250, "poll_level_ms": 250,
    "debounce_ms": 150, "timeout_ms": 1000, "retry": 2, "write_delay_ms": 0, "post_write_delay_ms": 0,
    "cat_protocol": PROTOCOL_RIGCTLD, "s9_dbfs": DEFAULT_S9_DBFS,
}


def language_name(code: str) -> str:
    name = QLocale(code).nativeLanguageName()
    return name[:1].upper() + name[1:] if name else code


def suggest_poll_ms(latency_ms: float) -> int:
    """A poll cycle is about three commands (frequency, mode, level): keep the radio < 1/3 busy."""
    return max(250, int(math.ceil(latency_ms * 9 / 50.0)) * 50)


def _combo(items: list[tuple[str, object]], editable: bool = False) -> QComboBox:
    combo = QComboBox()
    combo.setEditable(editable)
    for text, data in items:
        combo.addItem(text, data)
    return combo


def _select_data(combo: QComboBox, data, text_if_missing: bool = False) -> None:
    index = combo.findData(data)
    if index >= 0:
        combo.setCurrentIndex(index)
    elif text_if_missing and data not in (None, ""):
        combo.setEditText(str(data))
    else:
        combo.setCurrentIndex(0)


def _ms_spin(maximum: int = 10000, step: int = 50) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(0, maximum)
    spin.setSingleStep(step)
    spin.setSuffix(" ms")
    return spin


# -- listener (operator) ----------------------------------------------------------------
class ListenerForm(QWidget):
    changed = Signal()

    def __init__(self, languages: list[str], parent=None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)
        self.first_name = QLineEdit()
        self.last_name = QLineEdit()
        self.callsign = QLineEdit()
        self.callsign.setPlaceholderText(self.tr("optional"))
        self.callsign.textEdited.connect(lambda t: self.callsign.setText(t.upper()))
        self.region = QComboBox()
        names = {"1": self.tr("Region 1 — Europe, Africa, Middle East"), "2": self.tr("Region 2 — Americas"),
                 "3": self.tr("Region 3 — Asia and Oceania"), EXTENDED: self.tr("Extended — all regions")}
        for code in REGIONS:
            self.region.addItem(names[code], code)
        self.region.setItemData(
            self.region.findData(EXTENDED),
            self.tr("Uses the widest limits of the three ITU regions, so every band is recognised, even those "
               "that do not exist in your region (for example, longwave in the Americas). In exchange, "
               "some frequencies may fall in a band that does not apply in your region, such as "
               "7250 kHz, classified as 41m although in Region 2 it is amateur radio."),
            Qt.ItemDataRole.ToolTipRole,
        )
        self.region.setToolTip(self.tr("The band edges follow your ITU region. Changing it recalculates the band "
                                  "of every saved listening."))
        # Physical QSL address (IDEA.md §4.14): 4 lines, added to the email reports for paper QSL cards.
        self.qsl_address = QPlainTextEdit()
        self.qsl_address.setPlaceholderText(self.tr("Name\nStreet and number\nCity, postal code\nCountry"))
        self.qsl_address.setToolTip(self.tr("Up to 4 lines. The email reception reports include it so the "
                                            "station can send you a paper QSL card."))
        self.qsl_address.setTabChangesFocus(True)
        self.qsl_address.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        lines = self.qsl_address.fontMetrics().lineSpacing() * QSL_ADDRESS_LINES
        frame = self.qsl_address.frameWidth() * 2 + int(self.qsl_address.document().documentMargin() * 2)
        self.qsl_address.setFixedHeight(lines + frame + 2)
        self.language = QComboBox()
        self.language.addItem(self.tr("Automatic (system language)"), "auto")
        for code in languages:
            self.language.addItem(language_name(code), code)
        form.addRow(self.tr("First name"), self.first_name)
        form.addRow(self.tr("Last name"), self.last_name)
        form.addRow(self.tr("Callsign"), self.callsign)
        form.addRow(self.tr("Physical QSL Address"), self.qsl_address)
        form.addRow(self.tr("ITU region"), self.region)
        form.addRow(self.tr("Interface language"), self.language)
        for w in (self.first_name, self.last_name, self.callsign, self.qsl_address):
            w.textChanged.connect(self.changed)
        for c in (self.region, self.language):
            c.currentIndexChanged.connect(self.changed)

    def load(self, values: dict) -> None:
        self.first_name.setText(values.get("first_name") or "")
        self.last_name.setText(values.get("last_name") or "")
        self.callsign.setText(values.get("callsign") or "")
        self.qsl_address.setPlainText(values.get("qsl_address") or "")
        _select_data(self.region, values.get("itu_region") or EXTENDED)
        language = values.get("ui_language") or "en"
        if self.language.findData(language) < 0:
            language = "en"
        _select_data(self.language, language)

    def values(self) -> dict:
        return {"first_name": self.first_name.text().strip(), "last_name": self.last_name.text().strip(),
                "callsign": self.callsign.text().strip().upper(),
                "qsl_address": "\n".join(qsl_address_lines(self.qsl_address.toPlainText())),
                "itu_region": self.region.currentData(),
                "ui_language": self.language.currentData()}

    def problem(self) -> str | None:
        return None


# -- location ---------------------------------------------------------------------------
class LocationForm(QWidget):
    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText(self.tr("e.g. Home — Havana"))
        self.country = QLineEdit()
        self.province = QLineEdit()
        self.city = QLineEdit()
        self.grid = QLineEdit()
        self.grid.setPlaceholderText(self.tr("optional, e.g. EL83ra"))
        self.grid.setMaxLength(6)
        self.grid.setValidator(QRegularExpressionValidator(QRegularExpression(r"^[A-Ra-r]{0,2}[0-9]{0,2}[A-Xa-x]{0,2}$"), self))
        self.grid.setToolTip(self.tr("Maidenhead grid locator: 4 or 6 characters (AA00 or AA00aa)."))
        form.addRow(self.tr("Name"), self.name)
        form.addRow(self.tr("Country"), self.country)
        form.addRow(self.tr("Province / state"), self.province)
        form.addRow(self.tr("City"), self.city)
        form.addRow(self.tr("Grid locator"), self.grid)
        for w in (self.name, self.country, self.province, self.city, self.grid):
            w.textChanged.connect(self.changed)

    def load(self, values: dict) -> None:
        self.name.setText(values.get("name") or "")
        self.country.setText(values.get("country") or "")
        self.province.setText(values.get("province") or "")
        self.city.setText(values.get("city") or "")
        self.grid.setText(values.get("grid_locator") or "")

    def values(self) -> dict:
        grid = self.grid.text().strip()
        if len(grid) >= 4:
            grid = grid[:2].upper() + grid[2:4] + grid[4:].lower()
        return {"name": self.name.text().strip(), "country": self.country.text().strip(),
                "province": self.province.text().strip(), "city": self.city.text().strip(),
                "grid_locator": grid or None}

    def problem(self) -> str | None:
        v = self.values()
        if not v["name"]:
            return self.tr("The listening profile needs a name.")
        if v["grid_locator"] and not GRID_RE.match(v["grid_locator"]):
            return self.tr("The grid locator must look like AA00 or AA00aa.")
        return None


# -- antenna ----------------------------------------------------------------------------
class AntennaForm(QWidget):
    changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)
        self.name = QLineEdit()
        self.notes = QPlainTextEdit()
        self.notes.setPlaceholderText(self.tr("optional: length, height, orientation…"))
        self.notes.setMaximumHeight(120)
        form.addRow(self.tr("Name"), self.name)
        form.addRow(self.tr("Notes"), self.notes)
        self.name.textChanged.connect(self.changed)
        self.notes.textChanged.connect(self.changed)

    def load(self, values: dict) -> None:
        self.name.setText(values.get("name") or "")
        self.notes.setPlainText(values.get("notes") or "")

    def values(self) -> dict:
        return {"name": self.name.text().strip(), "notes": self.notes.toPlainText().strip()}

    def problem(self) -> str | None:
        return None if self.values()["name"] else self.tr("The antenna needs a name.")


# -- radio ------------------------------------------------------------------------------
class ConnectionTest(QThread):
    """Probar conexión: read frequency, mode and level, measure the real response time."""

    done = Signal(bool, dict)

    def __init__(self, cfg: RadioCatConfig, reads: int = 8, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.reads = reads

    def run(self) -> None:
        process = None
        result: dict = {}
        try:
            host, port = self.cfg.host, self.cfg.port
            if self.cfg.backend == CatBackend.MANAGED:
                process = RigctldProcess(self.cfg)
                port = process.start()
                host = process.host
            with make_client(self.cfg, host, port) as client:
                result["freq_hz"] = client.get_freq()
                result["mode"] = normalize_mode(client.get_mode().mode)
                result["strength"] = client.supports_strength()
                if result["strength"]:
                    result["level_db"] = client.get_strength_db()
                    if isinstance(client, GqrxClient):
                        result["dbfs"] = result["level_db"] + client.s9_dbfs
                times = []
                for _ in range(self.reads):
                    start = time.perf_counter()
                    client.get_freq()
                    times.append((time.perf_counter() - start) * 1000)
                result["latency_ms"] = sum(times) / len(times)
                result["suggested_ms"] = suggest_poll_ms(result["latency_ms"])
            self.done.emit(True, result)
        except (RigError, OSError, RuntimeError, ValueError) as exc:
            self.done.emit(False, {"error": str(exc)})
        finally:
            if process is not None:
                process.stop()


class RadioForm(QWidget):
    changed = Signal()

    def __init__(self, parent=None, compact: bool = False) -> None:
        super().__init__(parent)
        self._loading = False
        self.test: ConnectionTest | None = None
        self.last_test: dict | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        top = QFormLayout()
        self.name = QLineEdit()
        self.name.setPlaceholderText(self.tr("e.g. Yaesu FT-991A"))
        self.has_cat = QCheckBox(self.tr("This radio supports CAT control (hamlib)"))
        top.addRow(self.tr("Name"), self.name)
        top.addRow("", self.has_cat)
        outer.addLayout(top)

        # Connection
        self.cat_box = QGroupBox(self.tr("CAT connection"))
        cat = QVBoxLayout(self.cat_box)
        self.managed = QRadioButton(self.tr("Launch rigctld (managed by SWL Notes)"))
        self.external = QRadioButton(self.tr("Connect to an existing rigctld (client mode)"))
        self.gqrx = QRadioButton(self.tr("GQRX remote control (SDR receiver)"))
        group = QButtonGroup(self)
        group.addButton(self.managed)
        group.addButton(self.external)
        group.addButton(self.gqrx)
        managed_note = QLabel(self.tr("The app starts rigctld when this radio is selected and stops it on exit "
                                 "or when changing radio."))
        external_note = QLabel(self.tr("For a radio on another computer or shared with WSJT-X / fldigi. The app "
                                  "never starts or stops it."))
        for note in (managed_note, external_note):
            note.setWordWrap(True)
            note.setEnabled(False)

        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.addItem("", None)
        for m in hamlib_models():
            self.model.addItem(m.label, m.number)
        completer = QCompleter(self.model.model(), self.model)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.model.setCompleter(completer)
        self.model.lineEdit().setPlaceholderText(self.tr("type to search: FT-991, IC-7300…"))
        default = self.tr("(default)")
        self.port = _combo([(p, p) for p in serial_ports()], editable=True)
        self.port.setMinimumWidth(220)
        self.baud = _combo([(default, None)] + [(str(b), b) for b in BAUDS])
        self.bits = _combo([(default, None), ("7", 7), ("8", 8)])
        self.parity = _combo([(default, None), (self.tr("None"), "None"), (self.tr("Odd"), "Odd"), (self.tr("Even"), "Even"),
                              (self.tr("Mark"), "Mark"), (self.tr("Space"), "Space")])
        self.stop = _combo([(default, None), ("1", 1), ("2", 2)])
        self.handshake = _combo([(default, None), (self.tr("None"), "None"), ("XON/XOFF", "XONXOFF"),
                                 (self.tr("Hardware"), "Hardware")])
        self.civ = QLineEdit()
        self.civ.setPlaceholderText("—")
        self.civ.setToolTip(self.tr("Icom only: CI-V address in hex, e.g. 0x94. Empty = the model's default."))
        self.civ.setMaximumWidth(90)

        self.managed_box = QFrame()
        grid = QGridLayout(self.managed_box)
        grid.setContentsMargins(24, 0, 0, 0)
        grid.addWidget(managed_note, 0, 0, 1, 6)
        grid.addWidget(QLabel(self.tr("Hamlib model")), 1, 0)
        grid.addWidget(self.model, 1, 1, 1, 5)
        grid.addWidget(QLabel(self.tr("Serial port")), 2, 0)
        grid.addWidget(self.port, 2, 1, 1, 3)
        grid.addWidget(QLabel(self.tr("Baud")), 2, 4)
        grid.addWidget(self.baud, 2, 5)
        fmt = QHBoxLayout()
        for label, widget in ((self.tr("Bits"), self.bits), (self.tr("Parity"), self.parity), (self.tr("Stop"), self.stop)):
            fmt.addWidget(QLabel(label))
            fmt.addWidget(widget)
        fmt.addStretch(1)
        grid.addWidget(QLabel(self.tr("Format")), 3, 0)
        grid.addLayout(fmt, 3, 1, 1, 5)
        grid.addWidget(QLabel(self.tr("Handshake")), 4, 0)
        grid.addWidget(self.handshake, 4, 1)
        grid.addWidget(QLabel(self.tr("CI-V address")), 4, 2)
        grid.addWidget(self.civ, 4, 3)

        self.host = QLineEdit()
        self.tcp_port = QSpinBox()
        self.tcp_port.setRange(1, 65535)
        self.external_box = QFrame()
        ext = QGridLayout(self.external_box)
        ext.setContentsMargins(24, 0, 0, 0)
        ext.addWidget(external_note, 0, 0, 1, 4)
        ext.addWidget(QLabel(self.tr("Host : port")), 1, 0)
        ext.addWidget(self.host, 1, 1)
        ext.addWidget(QLabel(":"), 1, 2)
        ext.addWidget(self.tcp_port, 1, 3)
        ext.setColumnStretch(1, 1)

        cat.addWidget(self.managed)
        cat.addWidget(self.managed_box)
        cat.addWidget(self.external)
        cat.addWidget(self.external_box)

        # GQRX (IDEA.md §7.2): its own protocol on port 7356; levels in dBFS, calibrated to S9.
        gqrx_note = QLabel(self.tr("GQRX → Tools → Remote control must be on. GQRX is not hamlib: the app "
                                   "speaks its own protocol. Its level is in dBFS and depends on the SDR's gain, "
                                   "so choose the dBFS that reads as S9."))
        gqrx_note.setWordWrap(True)
        gqrx_note.setEnabled(False)
        self.gqrx_host = QLineEdit()
        self.gqrx_port = QSpinBox()
        self.gqrx_port.setRange(1, 65535)
        self.s9_dbfs = QDoubleSpinBox()
        self.s9_dbfs.setRange(-160.0, 0.0)
        self.s9_dbfs.setDecimals(1)
        self.s9_dbfs.setSingleStep(1.0)
        self.s9_dbfs.setSuffix(" dBFS")
        self.s9_dbfs.setToolTip(self.tr("GQRX's signal level that the S-meter shows as S9 "
                                        "(6 dB per S unit below it). ⟳ Test connection shows the current dBFS."))
        self.gqrx_box = QFrame()
        gq = QGridLayout(self.gqrx_box)
        gq.setContentsMargins(24, 0, 0, 0)
        gq.addWidget(gqrx_note, 0, 0, 1, 4)
        gq.addWidget(QLabel(self.tr("Host : port")), 1, 0)
        gq.addWidget(self.gqrx_host, 1, 1)
        gq.addWidget(QLabel(":"), 1, 2)
        gq.addWidget(self.gqrx_port, 1, 3)
        gq.addWidget(QLabel(self.tr("S9 is")), 2, 0)
        gq.addWidget(self.s9_dbfs, 2, 1)
        gq.setColumnStretch(1, 1)
        cat.addWidget(self.gqrx)
        cat.addWidget(self.gqrx_box)
        outer.addWidget(self.cat_box)

        # Advanced timing
        self.advanced_toggle = QToolButton()
        self.advanced_toggle.setText(self.tr("Advanced — CAT timing"))
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced = QFrame()
        adv = QGridLayout(self.advanced)
        self.poll_freq = _ms_spin()
        self.poll_level = _ms_spin()
        self.debounce = _ms_spin(5000)
        self.timeout = _ms_spin(30000, 100)
        self.retry = QSpinBox()
        self.retry.setRange(0, 10)
        self.write_delay = _ms_spin(1000, 1)
        self.post_write_delay = _ms_spin(1000, 1)
        rows = (
            (self.tr("Frequency polling"), self.poll_freq, None, self.tr("Slow radios (old, 4800 bps): 500–1000 ms")),
            (self.tr("S level polling"), self.poll_level, None, self.tr("0 = off (or if the radio does not report a level)")),
            (self.tr("Send delay (debounce)"), self.debounce, None, self.tr("Wait after the last turn of the wheel")),
            (self.tr("Timeout · Retries"), self.timeout, self.retry, self.tr("hamlib timeout / retry")),
            (self.tr("Byte delay · after command"), self.write_delay, self.post_write_delay,
             self.tr("hamlib write_delay / post_write_delay")),
        )
        for i, (label, a, b, note) in enumerate(rows):
            adv.addWidget(QLabel(label), i, 0)
            adv.addWidget(a, i, 1)
            if b is not None:
                adv.addWidget(b, i, 2)
            hint = QLabel(note)
            hint.setEnabled(False)
            adv.addWidget(hint, i, 3)
        adv.setColumnStretch(3, 1)
        self.advanced.setVisible(False)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        outer.addWidget(self.advanced_toggle)
        outer.addWidget(self.advanced)

        # Connection test
        test_row = QHBoxLayout()
        self.test_button = QPushButton(self.tr("⟳ Test connection"))
        self.test_result = QLabel()
        self.test_result.setWordWrap(True)
        self.test_result.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.apply_button = QPushButton(self.tr("Apply"))
        self.apply_button.setToolTip(self.tr("Use the suggested polling interval"))
        self.apply_button.hide()
        test_row.addWidget(self.test_button)
        test_row.addWidget(self.test_result, 1)
        test_row.addWidget(self.apply_button)
        self.test_area = QWidget()
        self.test_area.setLayout(test_row)
        outer.addWidget(self.test_area)
        outer.addStretch(1)
        if compact:
            self.advanced_toggle.hide()

        self.test_button.clicked.connect(self.run_test)
        self.apply_button.clicked.connect(self.apply_suggestion)
        self.has_cat.toggled.connect(self._update_enabled)
        self.managed.toggled.connect(self._update_enabled)
        for w in (self.name, self.civ, self.host, self.gqrx_host):
            w.textChanged.connect(self._changed)
        self.gqrx_port.valueChanged.connect(self._changed)
        self.s9_dbfs.valueChanged.connect(self._changed)
        self.gqrx.toggled.connect(self._update_enabled)
        self.gqrx.toggled.connect(self._changed)
        for c in (self.model, self.port, self.baud, self.bits, self.parity, self.stop, self.handshake):
            c.currentIndexChanged.connect(self._changed)
        self.port.editTextChanged.connect(self._changed)
        for s in (self.tcp_port, self.poll_freq, self.poll_level, self.debounce, self.timeout, self.retry,
                  self.write_delay, self.post_write_delay):
            s.valueChanged.connect(self._changed)
        self.has_cat.toggled.connect(self._changed)
        self.managed.toggled.connect(self._changed)
        self.load(RADIO_DEFAULTS)

    def _changed(self, *_args) -> None:
        if not self._loading:
            self.changed.emit()

    def _toggle_advanced(self, shown: bool) -> None:
        self.advanced.setVisible(shown)
        self.advanced_toggle.setArrowType(Qt.ArrowType.DownArrow if shown else Qt.ArrowType.RightArrow)

    def _update_enabled(self, *_args) -> None:
        cat = self.has_cat.isChecked()
        self.cat_box.setEnabled(cat)
        self.advanced.setEnabled(cat)
        self.advanced_toggle.setEnabled(cat)
        self.test_area.setEnabled(cat)
        managed = self.managed.isChecked()
        self.managed_box.setEnabled(managed)
        self.external_box.setEnabled(self.external.isChecked())
        self.gqrx_box.setEnabled(self.gqrx.isChecked())
        # Options that only make sense when launching rigctld (IDEA.md §7.2).
        for w in (self.retry, self.write_delay, self.post_write_delay):
            w.setEnabled(managed)

    def load(self, values: dict) -> None:
        v = {**RADIO_DEFAULTS, **{k: values[k] for k in values.keys() if k in RADIO_DEFAULTS}}
        self._loading = True
        try:
            self.name.setText(v["name"] or "")
            self.has_cat.setChecked(bool(v["has_cat"]))
            gqrx = v["cat_protocol"] == PROTOCOL_GQRX
            (self.gqrx if gqrx else self.external if v["cat_backend"] == "external" else self.managed).setChecked(True)
            _select_data(self.model, v["hamlib_model"])
            if v["hamlib_model"] is not None and self.model.findData(v["hamlib_model"]) < 0:
                self.model.addItem(str(v["hamlib_model"]), v["hamlib_model"])
                _select_data(self.model, v["hamlib_model"])
            if v["serial_port"] and self.port.findData(v["serial_port"]) < 0:
                self.port.addItem(v["serial_port"], v["serial_port"])
            _select_data(self.port, v["serial_port"])
            if not v["serial_port"]:
                self.port.setEditText("")
            _select_data(self.baud, v["baud"])
            _select_data(self.bits, v["data_bits"])
            _select_data(self.parity, v["parity"])
            _select_data(self.stop, v["stop_bits"])
            _select_data(self.handshake, v["handshake"])
            self.civ.setText(v["civ_address"] or "")
            host, port = v["rigctld_host"] or "127.0.0.1", int(v["rigctld_port"] or 4532)
            self.host.setText("127.0.0.1" if gqrx else host)
            self.tcp_port.setValue(4532 if gqrx else port)
            self.gqrx_host.setText(host if gqrx else "127.0.0.1")
            self.gqrx_port.setValue(port if gqrx else GQRX_PORT)
            self.s9_dbfs.setValue(float(v["s9_dbfs"] if v["s9_dbfs"] is not None else DEFAULT_S9_DBFS))
            self.poll_freq.setValue(v["poll_freq_ms"])
            self.poll_level.setValue(v["poll_level_ms"])
            self.debounce.setValue(v["debounce_ms"])
            self.timeout.setValue(v["timeout_ms"])
            self.retry.setValue(v["retry"])
            self.write_delay.setValue(v["write_delay_ms"])
            self.post_write_delay.setValue(v["post_write_delay_ms"])
            self.test_result.clear()
            self.apply_button.hide()
            self.last_test = None
        finally:
            self._loading = False
        self._update_enabled()

    def _model_number(self) -> int | None:
        data = self.model.currentData()
        if data is not None and self.model.currentText() == self.model.itemText(self.model.currentIndex()):
            return data
        text = self.model.currentText().strip()
        match = re.search(r"\((\d+)\)$", text) or re.fullmatch(r"(\d+)", text)
        if match:
            return int(match.group(1))
        index = self.model.findText(text, Qt.MatchFlag.MatchFixedString)
        return self.model.itemData(index) if index >= 0 else None

    def values(self) -> dict:
        return {
            "name": self.name.text().strip(),
            "has_cat": int(self.has_cat.isChecked()),
            "cat_backend": "managed" if self.managed.isChecked() else "external",
            "cat_protocol": PROTOCOL_GQRX if self.gqrx.isChecked() else PROTOCOL_RIGCTLD,
            "s9_dbfs": self.s9_dbfs.value(),
            "hamlib_model": self._model_number(),
            "serial_port": self.port.currentText().strip() or None,
            "baud": self.baud.currentData(),
            "data_bits": self.bits.currentData(),
            "parity": self.parity.currentData(),
            "stop_bits": self.stop.currentData(),
            "handshake": self.handshake.currentData(),
            "civ_address": self.civ.text().strip() or None,
            "rigctld_host": (self.gqrx_host if self.gqrx.isChecked() else self.host).text().strip() or "127.0.0.1",
            "rigctld_port": (self.gqrx_port if self.gqrx.isChecked() else self.tcp_port).value(),
            "poll_freq_ms": self.poll_freq.value(),
            "poll_level_ms": self.poll_level.value(),
            "debounce_ms": self.debounce.value(),
            "timeout_ms": self.timeout.value(),
            "retry": self.retry.value(),
            "write_delay_ms": self.write_delay.value(),
            "post_write_delay_ms": self.post_write_delay.value(),
        }

    def problem(self) -> str | None:
        v = self.values()
        if not v["name"]:
            return self.tr("The radio needs a name.")
        if v["has_cat"] and v["cat_backend"] == "managed":
            if v["hamlib_model"] is None:
                return self.tr("Choose the hamlib model of the radio, or untick CAT.")
            if not v["serial_port"]:
                return self.tr("Choose the serial port of the radio.")
        return None

    def cat_config(self) -> RadioCatConfig:
        return cat_config_from_row(self.values())

    # -- test ------------------------------------------------------------------------
    def run_test(self) -> None:
        problem = self.problem()
        if problem:
            self.test_result.setText("⚠ " + problem)
            return
        if self.test is not None and self.test.isRunning():
            return
        self.test_button.setEnabled(False)
        self.apply_button.hide()
        self.test_result.setText(self.tr("Testing…"))
        self.test = ConnectionTest(self.cat_config(), parent=self)
        self.test.done.connect(self._test_done)
        self.test.start()

    def _test_done(self, ok: bool, result: dict) -> None:
        self.test_button.setEnabled(True)
        self.last_test = result if ok else None
        if not ok:
            self.test_result.setText("✗ " + self.tr("No answer: {error}").format(error=result.get("error", "")))
            return
        level = format_s_meter(result["level_db"]) if result.get("strength") else self.tr("no S level")
        if "dbfs" in result:
            level += f" ({result['dbfs']:.1f} dBFS)"
        self.test_result.setText(
            self.tr("✓ {khz} kHz · {mode} · {level} — average response {latency} ms → suggested polling {poll} ms").format(
                khz=format_khz(result["freq_hz"]), mode=result["mode"], level=level,
                latency=f"{result['latency_ms']:.1f}" if result["latency_ms"] < 10 else f"{result['latency_ms']:.0f}", poll=result["suggested_ms"]))
        self.apply_button.setVisible(result["suggested_ms"] != self.poll_freq.value())

    def apply_suggestion(self) -> None:
        if not self.last_test:
            return
        poll = self.last_test["suggested_ms"]
        self.poll_freq.setValue(poll)
        if self.last_test.get("strength"):
            if self.poll_level.value():
                self.poll_level.setValue(poll)
        else:
            self.poll_level.setValue(0)
        self.apply_button.hide()

    def wait_for_test(self) -> None:
        if self.test is not None:
            self.test.wait()
