# SPDX-License-Identifier: GPL-3.0-or-later
"""Export dialog (IDEA.md §6.1, mockup/export.png) and the .zip backup (§8.1)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QDate, QLocale, Qt, QTimer
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from swl_notes.db.store import Store
from swl_notes.domain.bands import band_by_code
from swl_notes.domain.formats import hhmm_z
from swl_notes.export.adif import to_adi, to_adx
from swl_notes.export.backup import backup_name, make_backup
from swl_notes.export.bundle import write_text, write_zip
from swl_notes.export.csv_export import CsvOptions, to_csv
from swl_notes.export.data import ALL, BAND, MONTH, RANGE, SESSION, YEAR, ExportData, Scope, collect
from swl_notes.export.human import LANGUAGES as HUMAN_LANGUAGES
from swl_notes.export.human import HumanOptions, to_human

CSV, ADIF, HUMAN = "csv", "adif", "human"
FORMATS = (CSV, ADIF, HUMAN)
PREVIEW_LINES = 400  # the preview shows the start of big exports
SETTING = "export_options"


@dataclass
class ExportResult:
    path: Path
    listenings: int
    missing: list[str]


class ExportDialog(QDialog):
    """Left: what, format, options, count and destination. Right: live preview."""

    def __init__(self, store: Store, data_dir: Path, ui_language: str, scope: Scope | None = None,
                 needle: str = "", clock: Callable[[], datetime] | None = None, parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.data_dir = Path(data_dir)
        self.ui_language = ui_language
        self.needle = needle.strip()
        self.clock = clock or (lambda: datetime.now(UTC))
        self.result: ExportResult | None = None
        self._data: ExportData | None = None
        self._dest_touched = False
        self.setWindowTitle(self.tr("Export — SWL Notes"))
        self.resize(1160, 720)
        self.export_dir = Path.home()
        self._loading = True
        self.preview_timer = QTimer(self, singleShot=True, interval=150, timeout=self.refresh)
        self._build()
        self._load_options(scope or Scope())
        self._loading = False
        self._sync_format()
        self.refresh()

    # -- construction ---------------------------------------------------------------
    def _bold(self, text: str) -> QLabel:
        label = QLabel(text)
        font = label.font()
        font.setBold(True)
        label.setFont(font)
        return label

    def _build(self) -> None:
        sessions = self.store.sessions()
        listenings = self.store.listenings()
        locale = QLocale(self.ui_language)

        # What to export
        self.scope_group = QButtonGroup(self)
        self.r_all = QRadioButton(self.tr("The whole log"))
        self.r_year = QRadioButton(self.tr("Year"))
        self.r_month = QRadioButton(self.tr("Month"))
        self.r_session = QRadioButton(self.tr("Selected session:"))
        self.r_range = QRadioButton(self.tr("UTC range"))
        for i, r in enumerate((self.r_all, self.r_year, self.r_month, self.r_session, self.r_range)):
            self.scope_group.addButton(r, i)
        self.year = QComboBox()
        self.month = QComboBox()
        years = sorted({lst.created_utc.year for lst in listenings}, reverse=True)
        for y in years:
            self.year.addItem(str(y), y)
        months = sorted({(lst.created_utc.year, lst.created_utc.month) for lst in listenings}, reverse=True)
        for y, m in months:
            name = locale.standaloneMonthName(m, QLocale.FormatType.LongFormat)
            self.month.addItem(f"{name[:1].upper()}{name[1:]} {y}", (y, m))
        self.session_label = QLabel()
        self.session_scope = Scope(SESSION, session_id=sessions[-1].id) if sessions else None
        self.first = QDateEdit(calendarPopup=True)
        self.last = QDateEdit(calendarPopup=True)
        for edit in (self.first, self.last):
            edit.setDisplayFormat("yyyy-MM-dd")
        if listenings:
            self.first.setDate(QDate(listenings[0].created_utc.date()))
            self.last.setDate(QDate(listenings[-1].created_utc.date()))
        else:
            self.first.setDate(QDate.currentDate())
            self.last.setDate(QDate.currentDate())
        self.only_search = QCheckBox(self.tr("Only what matches the tree search"))
        if self.needle:
            self.only_search.setText(self.tr("Only what matches the tree search: “{text}”").format(text=self.needle))
        else:
            self.only_search.setEnabled(False)
            self.only_search.setToolTip(self.tr("The search box of the tree is empty."))
        self.r_year.setEnabled(bool(years))
        self.r_month.setEnabled(bool(months))
        self.r_session.setEnabled(bool(sessions))

        what = QGridLayout()
        what.addWidget(self.r_all, 0, 0, 1, 3)
        what.addWidget(self.r_year, 1, 0)
        what.addWidget(self.year, 1, 1)
        what.addWidget(self.r_month, 2, 0)
        what.addWidget(self.month, 2, 1)
        what.addWidget(self.r_session, 3, 0)
        what.addWidget(self.session_label, 3, 1, 1, 2)
        range_row = QHBoxLayout()
        range_row.addWidget(self.first)
        range_row.addWidget(QLabel("→"))
        range_row.addWidget(self.last)
        range_row.addStretch(1)
        what.addWidget(self.r_range, 4, 0)
        what.addLayout(range_row, 4, 1, 1, 2)
        what.addWidget(self.only_search, 5, 0, 1, 3)
        what.setColumnStretch(2, 1)

        # Format: three segments
        self.format_group = QButtonGroup(self)
        segments = QHBoxLayout()
        segments.setSpacing(0)
        for i, (key, text) in enumerate(((CSV, "CSV"), (ADIF, "ADIF"), (HUMAN, "Human Text"))):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setMinimumWidth(90)
            button.setProperty("format", key)
            button.setStyleSheet("QPushButton:checked { background: palette(highlight);"
                                 " color: palette(highlighted-text); font-weight: bold; }")
            self.format_group.addButton(button, i)
            segments.addWidget(button)
        segments.addStretch(1)
        self.format_title = self._bold("")

        # Options per format
        self.stack = QStackedWidget()
        csv_page = QWidget()
        csv_form = QFormLayout(csv_page)
        csv_form.setContentsMargins(0, 0, 0, 0)
        self.csv_sep = QComboBox()
        self.csv_sep.addItem(self.tr("Comma ( , )"), ",")
        self.csv_sep.addItem(self.tr("Semicolon ( ; ) — Excel / LibreOffice in Spanish"), ";")
        self.csv_bom = QCheckBox(self.tr("UTF-8 BOM (helps Excel detect the accents)"))
        self.csv_db = QCheckBox(self.tr("S-meter in dB relative to S9 (instead of S7 / S9+10dB)"))
        csv_form.addRow(self.tr("Separator"), self.csv_sep)
        csv_form.addRow(self.csv_bom)
        csv_form.addRow(self.csv_db)
        adif_page = QWidget()
        adif_box = QVBoxLayout(adif_page)
        adif_box.setContentsMargins(0, 0, 0, 0)
        self.adi = QRadioButton(self.tr(".adi — ASCII, the most compatible (accents are lost)"))
        self.adx = QRadioButton(self.tr(".adx — XML, UTF-8 (keeps the accents)"))
        adif_box.addWidget(self.adi)
        adif_box.addWidget(self.adx)
        human_page = QWidget()
        human_form = QFormLayout(human_page)
        human_form.setContentsMargins(0, 0, 0, 0)
        self.human_lang = QComboBox()
        self.human_lang.addItem("English", "en")
        if self.ui_language in HUMAN_LANGUAGES and self.ui_language != "en":
            native = QLocale(self.ui_language).nativeLanguageName()
            self.human_lang.addItem(native[:1].upper() + native[1:], self.ui_language)
        self.human_nominal = QCheckBox(self.tr("Nominal frequency (round to kHz and add the exact one)"))
        self.human_attachments = QCheckBox(self.tr("Attachments on each line"))
        human_form.addRow(self.tr("Language of the text"), self.human_lang)
        human_form.addRow(self.human_nominal)
        human_form.addRow(self.human_attachments)
        for page in (csv_page, adif_page, human_page):
            self.stack.addWidget(page)
        self.with_media = QCheckBox(self.tr("Include attachment files (makes a .zip)"))

        self.summary = QLabel()
        self.summary.setFrameShape(QFrame.Shape.StyledPanel)
        self.summary.setMargin(8)
        self.summary.setWordWrap(True)

        self.dest = QLineEdit()
        browse = QPushButton("📁")
        browse.setFixedWidth(40)
        browse.setToolTip(self.tr("Choose the file"))
        browse.clicked.connect(self.browse)
        dest_row = QHBoxLayout()
        dest_row.addWidget(self.dest, 1)
        dest_row.addWidget(browse)

        left = QVBoxLayout()
        left.addWidget(self._bold(self.tr("What to export")))
        left.addLayout(what)
        left.addSpacing(8)
        left.addWidget(self._bold(self.tr("Format")))
        left.addLayout(segments)
        left.addSpacing(8)
        left.addWidget(self.format_title)
        left.addWidget(self.stack)
        left.addWidget(self.with_media)
        left.addSpacing(8)
        left.addWidget(self.summary)
        left.addSpacing(8)
        left.addWidget(self._bold(self.tr("Destination")))
        left.addLayout(dest_row)
        left.addStretch(1)

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.preview.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        preview_head = QHBoxLayout()
        preview_head.addWidget(self._bold(self.tr("Preview")))
        preview_head.addStretch(1)
        note = QLabel(self.tr("updates when the options change"))
        note.setEnabled(False)
        preview_head.addWidget(note)
        right = QVBoxLayout()
        right.addLayout(preview_head)
        right.addWidget(self.preview, 1)

        body = QHBoxLayout()
        left_widget = QWidget()
        left_widget.setLayout(left)
        left_widget.setFixedWidth(430)
        body.addWidget(left_widget)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        body.addWidget(line)
        body.addLayout(right, 1)

        self.copy_button = QPushButton(self.tr("⧉ Copy to clipboard"))
        self.copy_button.clicked.connect(self.copy)
        cancel = QPushButton(self.tr("Cancel"))
        cancel.clicked.connect(self.reject)
        self.export_button = QPushButton(self.tr("⇪ Export"))
        self.export_button.setDefault(True)
        self.export_button.clicked.connect(self.export)
        buttons = QHBoxLayout()
        buttons.addWidget(self.copy_button)
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.export_button)

        layout = QVBoxLayout(self)
        layout.addLayout(body, 1)
        layout.addLayout(buttons)

        for signal in (self.scope_group.idToggled, self.format_group.idToggled):
            signal.connect(lambda _id, checked: checked and self._changed())
        for combo in (self.year, self.month, self.csv_sep, self.human_lang):
            combo.currentIndexChanged.connect(self._changed)
        for edit in (self.first, self.last):
            edit.dateChanged.connect(self._changed)
        for box in (self.only_search, self.csv_bom, self.csv_db, self.human_nominal, self.human_attachments,
                    self.with_media, self.adi, self.adx):
            box.toggled.connect(self._changed)
        self.year.activated.connect(lambda _i: self.r_year.setChecked(True))
        self.month.activated.connect(lambda _i: self.r_month.setChecked(True))
        self.first.dateChanged.connect(lambda _d: self.r_range.setChecked(True))
        self.last.dateChanged.connect(lambda _d: self.r_range.setChecked(True))
        self.dest.textEdited.connect(lambda _t: setattr(self, "_dest_touched", True))

    # -- options --------------------------------------------------------------------
    def _load_options(self, scope: Scope) -> None:
        try:
            saved = json.loads(self.store.get_setting(SETTING, "") or "{}")
        except ValueError:
            saved = {}
        widgets = [self.scope_group, self.format_group, self.year, self.month, self.first, self.last]
        for w in widgets:
            w.blockSignals(True)
        fmt = saved.get("format", HUMAN)
        self.format_group.button(FORMATS.index(fmt) if fmt in FORMATS else 2).setChecked(True)
        self.csv_sep.setCurrentIndex(max(0, self.csv_sep.findData(saved.get("csv_sep", ","))))
        self.csv_bom.setChecked(bool(saved.get("csv_bom", False)))
        self.csv_db.setChecked(bool(saved.get("csv_db", False)))
        (self.adx if saved.get("adif_xml") else self.adi).setChecked(True)
        self.human_lang.setCurrentIndex(max(0, self.human_lang.findData(saved.get("human_lang", "en"))))
        self.human_nominal.setChecked(bool(saved.get("human_nominal", False)))
        self.human_attachments.setChecked(bool(saved.get("human_attachments", False)))
        self.with_media.setChecked(bool(saved.get("with_media", False)))
        self.export_dir = Path(saved.get("dir") or Path.home())
        self.set_scope(scope)
        for w in widgets:
            w.blockSignals(False)

    def save_options(self) -> None:
        self.store.set_setting(SETTING, json.dumps({
            "format": self.format(), "csv_sep": self.csv_sep.currentData(), "csv_bom": self.csv_bom.isChecked(),
            "csv_db": self.csv_db.isChecked(), "adif_xml": self.adx.isChecked(),
            "human_lang": self.human_lang.currentData(), "human_nominal": self.human_nominal.isChecked(),
            "human_attachments": self.human_attachments.isChecked(), "with_media": self.with_media.isChecked(),
            "dir": str(self.export_dir),
        }))

    def set_scope(self, scope: Scope) -> None:
        if scope.kind in (SESSION, BAND) and self.r_session.isEnabled():
            self.session_scope = scope
            self.r_session.setChecked(True)
        elif scope.kind == YEAR and self.year.findData(scope.year) >= 0:
            self.year.setCurrentIndex(self.year.findData(scope.year))
            self.r_year.setChecked(True)
        elif scope.kind == MONTH and self.month.findData((scope.year, scope.month)) >= 0:
            self.month.setCurrentIndex(self.month.findData((scope.year, scope.month)))
            self.r_month.setChecked(True)
        elif scope.kind == RANGE and scope.first and scope.last:
            self.first.setDate(QDate(scope.first))
            self.last.setDate(QDate(scope.last))
            self.r_range.setChecked(True)
        else:
            self.r_all.setChecked(True)
        if self.session_scope:
            session = self.store.get_session(self.session_scope.session_id)
            text = f"d{session.started_utc.day}, {hhmm_z(session.started_utc)}" if session else ""
            if self.session_scope.kind == BAND:
                text += f" · {band_by_code(self.session_scope.band, self.store.itu_region).label}"
            self.session_label.setText(f"<b>{text}</b>")

    def scope(self) -> Scope:
        needle = self.needle if self.only_search.isChecked() else ""
        checked = self.scope_group.checkedButton()
        if checked is self.r_year and self.year.currentData():
            return Scope(YEAR, year=self.year.currentData(), needle=needle)
        if checked is self.r_month and self.month.currentData():
            y, m = self.month.currentData()
            return Scope(MONTH, year=y, month=m, needle=needle)
        if checked is self.r_session and self.session_scope:
            s = self.session_scope
            return Scope(s.kind, session_id=s.session_id, band=s.band, needle=needle)
        if checked is self.r_range:
            first, last = self.first.date().toPython(), self.last.date().toPython()
            return Scope(RANGE, first=min(first, last), last=max(first, last), needle=needle)
        return Scope(ALL, needle=needle)

    def format(self) -> str:
        button = self.format_group.checkedButton()
        return button.property("format") if button else HUMAN

    def extension(self) -> str:
        if self.with_media.isChecked():
            return ".zip"
        return {CSV: ".csv", ADIF: ".adx" if self.adx.isChecked() else ".adi", HUMAN: ".txt"}[self.format()]

    def inner_extension(self) -> str:
        return {CSV: ".csv", ADIF: ".adx" if self.adx.isChecked() else ".adi", HUMAN: ".txt"}[self.format()]

    def default_name(self) -> str:
        scope = self.scope()
        if scope.kind == YEAR:
            slug = str(scope.year)
        elif scope.kind == MONTH:
            slug = f"{scope.year}-{scope.month:02d}"
        elif scope.kind in (SESSION, BAND):
            session = self.store.get_session(scope.session_id)
            slug = session.started_utc.strftime("%Y-%m-%d_%H%Mz") if session else "session"
            if scope.kind == BAND:
                slug += f"_{scope.band}"
        elif scope.kind == RANGE:
            slug = f"{scope.first:%Y-%m-%d}_{scope.last:%Y-%m-%d}"
        else:
            slug = "all"
        return f"swl-notes_{slug}"

    def _sync_format(self) -> None:
        fmt = self.format()
        self.stack.setCurrentIndex(FORMATS.index(fmt))
        self.format_title.setText({CSV: self.tr("CSV options"), ADIF: self.tr("ADIF options"),
                                   HUMAN: self.tr("Human Text options")}[fmt])
        if not self._dest_touched:
            self.dest.setText(str(self.export_dir / (self.default_name() + self.extension())))
        else:  # keep the user's name, follow the extension
            current = Path(self.dest.text())
            self.dest.setText(str(current.with_suffix(self.extension())))

    def _changed(self, *_args) -> None:
        if self._loading:
            return
        self._sync_format()
        self.preview_timer.start()

    # -- content --------------------------------------------------------------------
    def text(self, data: ExportData | None = None, with_media: bool | None = None) -> str:
        data = data if data is not None else collect(self.store, self.scope())
        media = self.with_media.isChecked() if with_media is None else with_media
        fmt = self.format()
        if fmt == CSV:
            return to_csv(data, CsvOptions(self.csv_sep.currentData(), self.csv_bom.isChecked(),
                                           self.csv_db.isChecked()), with_media=media)
        if fmt == ADIF:
            return (to_adx if self.adx.isChecked() else to_adi)(data, self.clock(), with_media=media)
        return to_human(data, HumanOptions(self.human_lang.currentData(), self.human_nominal.isChecked(),
                                           self.human_attachments.isChecked()))

    def refresh(self) -> None:
        self._data = collect(self.store, self.scope())
        s = self._data.summary()
        files = len(self._data.attachments)
        forms = {
            "listenings": (self.tr("<b>{n} listening</b>"), self.tr("<b>{n} listenings</b>")),
            "sessions": (self.tr("{n} session"), self.tr("{n} sessions")),
            "bands": (self.tr("{n} band"), self.tr("{n} bands")),
            "radios": (self.tr("{n} radio"), self.tr("{n} radios")),
            "antennas": (self.tr("{n} antenna"), self.tr("{n} antennas")),
            "files": (self.tr("{n} attachment file"), self.tr("{n} attachment files")),
        }
        counts = dict(s)
        if self.with_media.isChecked():
            counts["files"] = files
        parts = [forms[k][0 if n == 1 else 1].format(n=n) for k, n in counts.items()]
        self.summary.setText("📋 " + " · ".join(parts))
        text = self.text(self._data).lstrip("﻿")
        lines = text.splitlines()
        if len(lines) > PREVIEW_LINES:
            text = "\n".join(lines[:PREVIEW_LINES]) + "\n…"
        self.preview.setPlainText(text if self._data.entries else self.tr("Nothing to export with these options."))
        has = bool(self._data.entries)
        self.export_button.setEnabled(has)
        self.copy_button.setEnabled(has)

    def browse(self) -> None:
        ext = self.extension()
        path, _ = QFileDialog.getSaveFileName(self, self.tr("Export to"), self.dest.text(),
                                              self.tr("Export (*{ext})").format(ext=ext))
        if path:
            path = Path(path)
            if path.suffix.lower() != ext:
                path = path.with_suffix(ext)
            self.dest.setText(str(path))
            self._dest_touched = True

    def copy(self) -> None:
        QApplication.clipboard().setText(self.text(with_media=False).lstrip("﻿"))
        self.copy_button.setText(self.tr("✓ Copied"))
        QTimer.singleShot(1500, lambda: self.copy_button.setText(self.tr("⧉ Copy to clipboard")))
        self.save_options()

    def export(self) -> None:
        target = Path(self.dest.text().strip()).expanduser()
        if not target.name:
            return
        if target.suffix.lower() != self.extension():
            target = target.with_suffix(self.extension())
        if target.exists() and QMessageBox.question(
                self, self.tr("Export"), self.tr("{name} already exists. Replace it?").format(name=target.name)
        ) != QMessageBox.StandardButton.Yes:
            return
        data = collect(self.store, self.scope())
        ascii_only = self.format() == ADIF and not self.adx.isChecked()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if self.with_media.isChecked():
                inner = target.stem + self.inner_extension()
                missing = write_zip(target, inner, self.text(data, True), data, self.data_dir, ascii_only)
            else:
                write_text(target, self.text(data, False), ascii_only)
                missing = []
        except OSError as exc:
            QMessageBox.warning(self, self.tr("Export"), self.tr("Could not write {name}: {error}").format(
                name=target.name, error=exc.strerror or exc))
            return
        self.export_dir = target.parent
        self.save_options()
        self.result = ExportResult(target, len(data.entries), missing)
        self.accept()


def run_backup(parent: QWidget, store: Store, data_dir: Path, now: datetime) -> Path | None:
    """⚙ → General → *Back up to .zip…*: ask where, then write the backup. Returns its path."""
    translate = QCoreApplication.translate
    title = translate("Backup", "Backup")
    start = Path(store.get_setting("backup_dir", "") or Path.home()) / backup_name(now)
    path, _ = QFileDialog.getSaveFileName(parent, translate("Backup", "Back up to .zip"), str(start), "ZIP (*.zip)")
    if not path:
        return None
    target = Path(path) if path.lower().endswith(".zip") else Path(path + ".zip")
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        count = make_backup(store.conn, data_dir, target, lambda _i, _n: QApplication.processEvents())
    except Exception as exc:  # noqa: BLE001 - OSError, sqlite3 and zipfile errors are reported alike
        QApplication.restoreOverrideCursor()
        QMessageBox.warning(parent, title, translate("Backup", "The backup failed: {error}").format(error=exc))
        return None
    QApplication.restoreOverrideCursor()
    store.set_setting("backup_dir", str(target.parent))
    text = translate("Backup", "Backup written: {name}\n{n} files, {size} MB.")
    QMessageBox.information(parent, title, text.format(name=target.name, n=count,
                                                       size=f"{target.stat().st_size / 1e6:.1f}"))
    return target


def scope_for_key(key) -> Scope:
    """A tree node (year, month, session, band) → the scope the dialog opens with."""
    from swl_notes.ui.session_tree import BAND as T_BAND
    from swl_notes.ui.session_tree import MONTH as T_MONTH
    from swl_notes.ui.session_tree import SESSION as T_SESSION
    from swl_notes.ui.session_tree import YEAR as T_YEAR

    if key is None:
        return Scope()
    return {
        T_YEAR: lambda: Scope(YEAR, year=key.year),
        T_MONTH: lambda: Scope(MONTH, year=key.year, month=key.month),
        T_SESSION: lambda: Scope(SESSION, session_id=key.session_id),
        T_BAND: lambda: Scope(BAND, session_id=key.session_id, band=key.band),
    }.get(key.kind, lambda: Scope())()

