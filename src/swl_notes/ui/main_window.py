# SPDX-License-Identifier: GPL-3.0-or-later
"""Main window: toolbar, session tree, listening panel and status bar (IDEA.md §4.2–§4.4)."""

from __future__ import annotations

import contextlib
import html
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QLocale, QMimeData, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QImage, QKeySequence, QShortcut
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QWidget,
)

from swl_notes.audio import pipewire
from swl_notes.audio.flac import normalize_flac
from swl_notes.audio.player import AudioPlayer
from swl_notes.audio.recorder import AudioRecorder
from swl_notes.cat.config import cat_config_from_row
from swl_notes.cat.controller import CONNECTED, CONNECTING, ERROR, OFF, CatController
from swl_notes.db.store import Listening, Store
from swl_notes.domain import dial, mail, web_search
from swl_notes.domain.attachments import AttachmentService
from swl_notes.domain.bands import band_for
from swl_notes.domain.deletion import DeletionPlan, DeletionService
from swl_notes.domain.formats import format_khz, hhmm_z, utc_now
from swl_notes.domain.sessions import Equipment, MergeOption, SessionService, merge_sessions
from swl_notes.domain.station_book import StationBook
from swl_notes.domain.suggestions import Suggestions
from swl_notes.eibi.schedule import is_broadcast, on_air
from swl_notes.export import share
from swl_notes.export.data import SESSION as EXPORT_SESSION
from swl_notes.export.data import Scope, entry_for
from swl_notes.export.report import report_for
from swl_notes.paths import PERSONAL_DICT_NAME
from swl_notes.ui import theme
from swl_notes.ui.eibi import AUTO_SETTING as EIBI_AUTO
from swl_notes.ui.eibi import EibiService, eibi_items
from swl_notes.ui.export_dialog import ExportDialog, ExportResult, scope_for_key
from swl_notes.ui.fields import default_languages
from swl_notes.ui.listening_panel import EDITING, NEW, VIEWING, ListeningPanel
from swl_notes.ui.session_tree import BAND, LISTENING, MONTH, SESSION, YEAR, NodeKey, SessionTree, gap_text
from swl_notes.ui.settings.dialog import SettingsDialog, SettingsResult, gqrx_input_label, suggested_languages
from swl_notes.ui.settings.wizard import FirstRunWizard, needs_first_run
from swl_notes.ui.share_card import paint_card
from swl_notes.ui.spell import SpellChecker
from swl_notes.ui.station_book import StationBookWindow
from swl_notes.ui.widgets.attachments import file_urls, has_attachable, mmss

STATUS_TIMEOUT_MS = 8000


class MainWindow(QMainWindow):
    def __init__(self, store: Store, data_dir: Path, language: str = "en", clock=utc_now,
                 languages: list[str] | None = None, cat: CatController | None = None,
                 eibi: EibiService | None = None) -> None:
        super().__init__()
        self.store = store
        self.language = language
        self.languages = languages or ["en", "es"]  # interface languages offered in ⚙
        self.cat = cat if cat is not None else CatController(self)
        self.eibi = eibi if eibi is not None else EibiService(Path(data_dir), parent=self)
        self.cat_radio_id: int | None = None
        self.cat_radio_name = ""
        self.data_dir = Path(data_dir)
        self.clock = clock
        self.sessions = SessionService(store, clock)
        self.suggestions = Suggestions(store)
        self.deleter = DeletionService(store, self.data_dir)
        self.attachment_service = AttachmentService(store, self.data_dir, clock=clock)
        self.recorder = AudioRecorder(self)
        self.player = AudioPlayer(self)
        self._playing_entry = None
        self.setWindowTitle(self.tr("SWL Notes"))
        theme.apply_theme(store.get_setting("theme", theme.THEME_SYSTEM))

        self.book = StationBook(store)
        self.book_window: StationBookWindow | None = None
        self._last_saved_id: int | None = None  # "just saved": the panel is already blank for the next one
        self.checker = SpellChecker(self.data_dir / PERSONAL_DICT_NAME, ui_language=language)
        self.panel = ListeningPanel(self.checker)
        self.panel.region = store.itu_region
        self.tree = SessionTree(store, language)
        splitter = QSplitter()
        splitter.addWidget(self.tree)
        splitter.addWidget(self.panel)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([340, 860])
        self.splitter = splitter
        self.setCentralWidget(splitter)

        self._build_toolbar()
        self._build_statusbar()
        self._build_shortcuts()
        self._connect()

        self._refresh_equipment_lists()
        self._restore_equipment()
        self.enter_new(keep_frequency=False)
        self.reload_tree(reveal=True)
        self._restore_geometry()

        self.minute_timer = QTimer(self)
        self.minute_timer.timeout.connect(self._refresh_strip)
        self.minute_timer.start(15_000)
        self.update_cat()
        self._refresh_audio_inputs()
        self._recover_pending()
        self._update_transport()
        self.restart_listened()
        self.eibi.updated.connect(self._eibi_updated)
        self.eibi_timer = QTimer(self, singleShot=True, interval=3000,
                                 timeout=lambda: self.eibi.start_update(self.now()))
        if self.store.get_setting(EIBI_AUTO, "1") != "0":
            self.eibi_timer.start()  # after the window is up, never delaying it

    # -- construction ---------------------------------------------------------------
    def _build_toolbar(self) -> None:
        bar = QToolBar(self.tr("Main"))
        bar.setObjectName("mainToolbar")
        bar.setMovable(False)
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.settings_action = QAction(self.tr("⚙ Settings"), self)
        self.settings_action.setShortcut(QKeySequence("Ctrl+,"))
        self.settings_action.setToolTip(self.tr("Listener, listening profiles, radios, antennas, audio and "
                                                "general options (Ctrl+,)"))
        self.new_session_action = QAction(self.tr("＋ New session"), self)
        self.new_session_action.setShortcut(QKeySequence("Ctrl+N"))
        self.new_session_action.setToolTip(self.tr("Start a new session now, even if the current one is still open (Ctrl+N)"))
        self.export_action = QAction(self.tr("⇪ Export…"), self)
        self.export_action.setShortcut(QKeySequence("Ctrl+Shift+E"))
        self.export_action.setToolTip(self.tr("Export the log: CSV, ADIF or Human Text (Ctrl+Shift+E)"))
        self.station_book_action = QAction(self.tr("📖 Station Book"), self)
        self.station_book_action.setShortcut(QKeySequence("Ctrl+Shift+B"))
        self.station_book_action.setToolTip(self.tr("Stations' emails and addresses for reception reports "
                                                    "(Ctrl+Shift+B)"))
        for act in (self.settings_action, self.new_session_action, self.export_action, self.station_book_action):
            bar.addAction(act)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        bar.addWidget(spacer)
        self.about_action = QAction(self.tr("ⓘ About"), self)
        self.about_action.setShortcut(QKeySequence(Qt.Key.Key_F1))
        self.about_action.setToolTip(self.tr("Version, data folder and credits (F1)"))
        bar.addAction(self.about_action)
        self.addToolBar(bar)

    def _build_statusbar(self) -> None:
        self.cat_status = QLabel()
        self.statusBar().addPermanentWidget(self.cat_status)
        self.clock_label = QLabel()
        self.statusBar().addPermanentWidget(self.clock_label)
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self._tick_clock)
        self.clock_timer.start(1000)
        self._tick_clock()

    def _build_shortcuts(self) -> None:
        for seq in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(seq), self, activated=self.save)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.discard)
        QShortcut(QKeySequence("Ctrl+E"), self, activated=self.edit_loaded)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.record_toggle)
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self.play_toggle)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self.add_images)
        QShortcut(QKeySequence("Ctrl+B"), self, activated=self.panel.open_band_picker)

    def _connect(self) -> None:
        self.new_session_action.triggered.connect(self.force_new_session)
        self.settings_action.triggered.connect(self.open_settings)
        self.export_action.triggered.connect(lambda: self.open_export())
        self.station_book_action.triggered.connect(self.open_station_book)
        self.panel.attachments.emailStationClicked.connect(lambda: self.email_report(to_station=True))
        self.panel.attachments.emailClicked.connect(lambda: self.email_report(to_station=False))
        self.panel.attachments.shareClicked.connect(self.share_report)
        self.about_action.triggered.connect(self.show_about)
        self.tree.exportRequested.connect(self.open_export)
        self.panel.audioChanged.connect(self._remember_audio)
        self.panel.record_button.clicked.connect(self.record_toggle)
        self.panel.play_button.clicked.connect(self.play_toggle)
        self.panel.record_button.menuRequested.connect(self._show_recordings_menu)
        self.panel.play_button.menuRequested.connect(self._show_recordings_menu)
        self.panel.attachments.recordClicked.connect(self.record_toggle)
        self.panel.attachments.imageClicked.connect(self.add_images)
        self.panel.imagesOffered.connect(self.images_from_mime)
        att_list = self.panel.attachments.list
        att_list.openRequested.connect(self.open_entry)
        att_list.deleteRequested.connect(self.delete_entry)
        att_list.renameRequested.connect(self.rename_entry)
        att_list.folderRequested.connect(self.open_entry_folder)
        att_list.pasteRequested.connect(self.paste_image)
        att_list.addFilesRequested.connect(self.add_files)
        att_list.currentItemChanged.connect(lambda *_a: self._update_transport())
        self.recorder.progress.connect(lambda _s: self._update_transport())
        self.recorder.finished.connect(self._recording_finished)
        self.recorder.error.connect(lambda text: self.notify(self.tr("Recording error: {error}").format(error=text)))
        self.player.positionChanged.connect(lambda _s: self._update_transport())
        self.player.stopped.connect(self._update_transport)
        self.player.error.connect(lambda text: self.notify(self.tr("Playback error: {error}").format(error=text)))
        self.panel.catClicked.connect(self.cat.retry)
        self.panel.freq.edited.connect(self._user_frequency)
        self.panel.modeChosen.connect(self._user_mode)
        self.cat.frequencyRead.connect(self._radio_frequency)
        self.cat.modeRead.connect(self._radio_mode)
        self.cat.levelRead.connect(self._radio_level)
        self.cat.stateChanged.connect(self._cat_state)
        self.cat.strengthSupported.connect(lambda _s: self._update_meter())
        self.panel.saveRequested.connect(self.save)
        self.panel.discardRequested.connect(self.discard)
        self.panel.searchRequested.connect(self.search_for_it)
        self.panel.editRequested.connect(self.edit_loaded)
        self.panel.changed.connect(self._refresh_strip)
        self.panel.autoFillDue.connect(self._auto_fill)
        self.panel.candidateAccepted.connect(self.panel.apply_candidate)
        self.panel.stationFocused.connect(self.refresh_eibi)
        self.panel.frequencyChanged.connect(self._tuned)
        self.panel.frequencyChanged.connect(self._dial_band_changed)
        self.panel.dial.tuneRequested.connect(self.tune_from_dial)
        self.panel.dial.stationChosen.connect(lambda hz, _name: self.tune_from_dial(hz))
        self.panel.equipmentChanged.connect(self._remember_equipment)
        self.tree.viewRequested.connect(self.view_listening)
        self.tree.editRequested.connect(self.edit_listening)
        self.tree.deleteRequested.connect(self.delete_node)
        self.tree.mergeRequested.connect(self.merge_sessions)
        theme.notifier.changed.connect(self._theme_changed)

    # -- helpers --------------------------------------------------------------------
    def now(self) -> datetime:
        return self.clock()

    def notify(self, text: str) -> None:
        self.statusBar().showMessage(text, STATUS_TIMEOUT_MS)

    def _tick_clock(self) -> None:
        now = self.now()
        self.clock_label.setText(now.strftime("%H:%M:%S UTC"))
        if hasattr(self, "panel"):
            self._show_listened()
            if getattr(self, "_dial_minute", None) != now.replace(second=0, microsecond=0):
                self.refresh_dial()  # who is on air changes with the clock

    # -- band dial (IDEA.md §4.3) --------------------------------------------------------------
    def refresh_dial(self) -> None:
        now = self.now()
        self._dial_minute = now.replace(second=0, microsecond=0)
        hz = self.panel.freq.frequency_hz()
        if hz <= 0:
            self.panel.dial.set_stations([])
            return
        band = band_for(hz, self.panel.region)
        self._dial_band = band.code
        lo, hi = dial.dial_range(band.low_hz, band.high_hz)
        days = self.store.get_int_setting(dial.DAYS_SETTING, dial.DEFAULT_DAYS)
        active = self.sessions.active_session(now)
        session_id = active.id if active else None
        heard = self.store.heard_between(lo, hi, now - timedelta(days=days), session_id)
        eibi = []
        schedule = self.eibi.schedule(now) if self.eibi is not None and band.code not in dial.NO_EIBI_BANDS else None
        if schedule is not None:
            eibi = [e for e in schedule.entries
                    if lo <= e.khz * 1000 <= hi and is_broadcast(e) and on_air(e, now)]
        self.panel.dial.set_stations(dial.dial_stations(heard, eibi, now, days, session_id))

    def _dial_band_changed(self, hz: int) -> None:
        if hz > 0 and band_for(hz, self.panel.region).code != getattr(self, "_dial_band", None):
            self.refresh_dial()

    def tune_from_dial(self, hz: int) -> None:
        """A click on the dial: tune there (the CAT follows), as if typed."""
        self.panel.freq.set_frequency_hz(hz, user=True)

    # -- listened time (IDEA.md §4.3) ---------------------------------------------------
    def restart_listened(self) -> None:
        """Tuned in (a new frequency, a new or loaded listening): the count starts now."""
        self.tuned_at = self.now()
        self._tuned_hz = self.panel.freq.frequency_hz()
        self._show_listened()

    def listened_seconds(self) -> int:
        tuned_at = getattr(self, "tuned_at", None)  # (the clock ticks once while the window is built)
        return max(0, int((self.now() - tuned_at).total_seconds())) if tuned_at else 0

    def _tuned(self, hz: int) -> None:
        if self.panel.mode == EDITING:
            return
        tolerance = self.store.get_int_setting("station_tolerance_khz", 5) * 1000
        if abs(hz - getattr(self, "_tuned_hz", 0)) > tolerance:  # fine tuning keeps counting
            self.restart_listened()

    def _show_listened(self) -> None:
        panel = self.panel
        if panel.mode == NEW:
            panel.show_listened(self.listened_seconds(), live=True)
        else:
            panel.show_listened(panel.source.listened_s if panel.source else None, live=False)

    def _focus_search(self) -> None:
        self.tree.search.setFocus()
        self.tree.search.selectAll()

    def reload_tree(self, reveal: bool = False) -> None:
        status = self.sessions.status(self.now())
        active_id = status.session.id if status and status.active else None
        self.tree.reload(active_id)
        if hasattr(self, "panel"):
            self.refresh_dial()  # a new or changed listening may belong on it
        if reveal and status:
            self.tree.reveal_session(status.session.id)

    def _refresh_equipment_lists(self) -> None:
        none = self.tr("(not set)")
        self.panel.location.set_items(self.store.list_items("location"), none)
        self.panel.radio.set_items(self.store.list_items("radio"), none)
        self.panel.antenna.set_items(self.store.list_items("antenna"), none)
        self.panel.language.set_items(self.suggestions.languages(suggested_languages(self.store, default_languages())))

    def _restore_equipment(self) -> None:
        for combo, key in ((self.panel.location, "last_location_id"), (self.panel.radio, "last_radio_id"),
                           (self.panel.antenna, "last_antenna_id")):
            value = self.store.get_setting(key)
            combo.set_current_id(int(value) if value and value.isdigit() else None)

    def _remember_equipment(self) -> None:
        if self.panel.mode == VIEWING:
            return
        if self.panel.mode == NEW:
            for combo, key in ((self.panel.location, "last_location_id"), (self.panel.radio, "last_radio_id"),
                               (self.panel.antenna, "last_antenna_id")):
                value = combo.current_id()
                self.store.set_setting(key, "" if value is None else str(value))
            self.update_cat()

    def current_equipment(self) -> Equipment:
        def remembered(key: str) -> int | None:
            value = self.store.get_setting(key)
            return int(value) if value and value.isdigit() else None

        return Equipment(remembered("last_location_id"), remembered("last_radio_id"),
                         remembered("last_antenna_id"), self.panel.audio.currentText() or None)

    def _session_text(self) -> tuple[str, bool]:
        now = self.now()
        status = self.sessions.status(now)
        if not status or not status.active:
            return self.tr("no active session · saving starts a new one"), False
        minutes = int((now - status.last_activity).total_seconds() // 60)
        label = self.tree.session_label(status.session.started_utc)
        has_listenings = bool(self.store.listenings(status.session.id))
        text = (self.tr("{session} · last listening {minutes} min ago") if has_listenings
                else self.tr("{session} · started {minutes} min ago")).format(session=label, minutes=minutes)
        return text, status.closing_soon(now)

    def _refresh_strip(self) -> None:
        self._update_email_buttons()
        panel = self.panel
        if panel.mode == NEW:
            info, closing = self._session_text()
            panel.strip.set_state(NEW, self.tr("NEW LISTENING"), info, panel.dirty, closing)
        else:
            src = panel.source
            when = src.created_utc.strftime("%Y-%m-%d ") + hhmm_z(src.created_utc) if src else ""
            title = self.tr("VIEWING") if panel.mode == VIEWING else self.tr("EDITING")
            info = self.tr("listening of {when} · {khz} kHz").format(when=when, khz=format_khz(src.freq_hz)) if src else ""
            panel.strip.set_state(panel.mode, title, info, panel.dirty)

    # -- modes ------------------------------------------------------------------------
    def confirm_leave(self) -> bool:
        """Unsaved changes? Ask Save / Discard / Cancel. Returns True if it is OK to go on."""
        if not self.confirm_stop_recording():
            return False
        if not self.panel.dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self.tr("Unsaved changes"))
        text = self.tr("The current listening has unsaved changes.")
        if self.panel.pending:
            text += "\n" + self._pending_trash_text()
        box.setText(text)
        box.setStandardButtons(QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                               | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        answer = box.exec()
        if answer == QMessageBox.StandardButton.Save:
            return self.save()
        if answer == QMessageBox.StandardButton.Discard:
            self._drop_pending()
            return True
        return False

    def enter_new(self, keep_frequency: bool = True) -> None:
        self._restore_equipment()
        self.panel.set_mode(NEW)
        self.panel.clear_for_new(keep_frequency)
        self.restart_listened()
        self.panel.show_attachments(self.data_dir)
        self._update_transport()
        self._refresh_strip()
        self.panel.freq.setFocus()

    def _names_for(self, lst: Listening) -> dict:
        session = self.store.get_session(lst.session_id)
        return {
            "radio_name": self.store.names("radio").get(lst.radio_id),
            "antenna_name": self.store.names("antenna").get(lst.antenna_id),
            "location_id": session.location_id if session else None,
            "location_name": self.store.names("location").get(session.location_id) if session else None,
        }

    def view_listening(self, listening_id: int) -> bool:
        if self.panel.source and self.panel.source.id == listening_id and self.panel.mode == VIEWING:
            return True
        if not self.confirm_leave():
            return False
        lst = self.store.get_listening(listening_id)
        if lst is None:
            return False
        self.panel.set_mode(VIEWING)
        self.panel.load(lst, **self._names_for(lst))
        self._load_attachments(lst.id)
        self.refresh_eibi()
        self._tune_to(lst)
        self.restart_listened()  # saving from here makes a new listening: it counts from now
        self._refresh_strip()
        self.tree.select_listening(listening_id)
        return True

    def edit_listening(self, listening_id: int) -> bool:
        current = self.panel.source
        if not (current and current.id == listening_id and self.panel.mode == VIEWING and not self.panel.dirty):
            if not self.confirm_leave():
                return False
            lst = self.store.get_listening(listening_id)
            if lst is None:
                return False
            self.panel.load(lst, **self._names_for(lst))
            self._load_attachments(lst.id)
            self.refresh_eibi()
            self._tune_to(lst)
        self.panel.set_mode(EDITING)
        self.panel.dirty = False
        self._show_listened()
        self._refresh_strip()
        self.panel.station.setFocus()
        return True

    def edit_loaded(self) -> None:
        if self.panel.mode == VIEWING and self.panel.source:
            self.edit_listening(self.panel.source.id)

    def discard(self) -> None:
        if not self.confirm_stop_recording():
            return
        if self.panel.mode == EDITING and self.panel.source:
            src_id = self.panel.source.id
            if self.panel.pending and not self._ask(self._pending_trash_text(), self.tr("Discard")):
                return
            self._drop_pending()
            self.panel.dirty = False
            self.view_listening_force(src_id)
            return
        if self.panel.mode == NEW and not self.panel.dirty:
            return
        question = self.tr("Discard this listening?")
        if self.panel.pending:
            question += "\n" + self._pending_trash_text()
        if (self.panel.mode == NEW or self.panel.pending) and not self._ask(question, self.tr("Discard")):
            return
        self._drop_pending()
        self.panel.dirty = False
        self.enter_new()

    # -- Station Book and email reports (IDEA.md §4.14) ------------------------------------
    def open_station_book(self) -> StationBookWindow:
        if self.book_window is None:
            self.book_window = StationBookWindow(self.book, self)
            self.book_window.changed.connect(self._update_email_buttons)
        self.book_window.show()
        self.book_window.raise_()
        self.book_window.activateWindow()
        return self.book_window

    def email_listening_id(self) -> int | None:
        """The listening shown (viewing / editing), or the one just saved while the panel waits for the next."""
        if self.panel.source is not None:
            return self.panel.source.id
        if self._last_saved_id is not None and self.store.get_listening(self._last_saved_id) is None:
            self._last_saved_id = None
        return self._last_saved_id

    def _update_email_buttons(self) -> None:
        area = self.panel.attachments
        listening_id = self.email_listening_id()
        lst = self.store.get_listening(listening_id) if listening_id is not None else None
        area.email_button.setEnabled(lst is not None)
        for network, button in area.share_buttons.items():
            button.setEnabled(lst is not None)
            button.setToolTip(self.share_tooltip(network) if lst is not None
                              else self.tr("Show or save a listening first."))
        station = self.book.find(lst.station) if lst is not None else None
        area.email_station_button.setEnabled(bool(station and station.emails))
        if lst is None:
            tip = self.tr("Show or save a listening first.")
            area.email_button.setToolTip(tip)
            area.email_station_button.setToolTip(tip)
            return
        what = self.tr("{station} · {khz} kHz · {time}").format(
            station=lst.station or "—", khz=format_khz(lst.freq_hz), time=hhmm_z(lst.created_utc))
        area.email_button.setToolTip(self.tr("New email with the report of {what} and its attachments, "
                                             "without a recipient").format(what=what))
        if station and station.emails:
            area.email_station_button.setToolTip(self.tr("Email the report of {what} to {name}: {emails}").format(
                what=what, name=station.name, emails=", ".join(station.emails)))
        elif station:
            area.email_station_button.setToolTip(self.tr("“{name}” has no email in the Station Book.")
                                                 .format(name=station.name))
        else:
            area.email_station_button.setToolTip(self.tr("“{station}” is not in the Station Book (by name or "
                                                         "alias).").format(station=lst.station or "—"))

    def email_report(self, to_station: bool) -> str:
        """Open a draft in the mail program. Returns how (``xdg-email`` / ``mailto``) or ``""``."""
        if self.panel.mode == EDITING and self.panel.dirty and not self.save():
            return ""
        listening_id = self.email_listening_id()
        found = entry_for(self.store, listening_id) if listening_id is not None else None
        if found is None:
            self.notify(self.tr("Show or save a listening first."))
            return ""
        entry, operator = found
        station = self.book.find(entry.listening.station)
        if to_station and not (station and station.emails):
            self.notify(self.tr("No email for this station in the Station Book."))
            return ""
        report = report_for(entry, operator, self.data_dir,
                            to=station.emails if to_station else [],
                            person=station.person if to_station else "",
                            station_name=station.name if station else "")
        how = mail.compose(report.to, report.subject, report.body, report.files,
                           start=self.start_detached, open_url=lambda url: QDesktopServices.openUrl(QUrl(url)))
        if how == "mailto" and report.files:
            self.notify(self.tr("Email opened without attachments (no mail program accepts them): "
                                "attach them yourself."))
        elif how:
            self.notify(self.tr("Email opened in your mail program."))
        else:
            self.notify(self.tr("Could not open the mail program."))
        return how

    def share_tooltip(self, network: str) -> str:
        name = {share.X: "X", share.FACEBOOK: "Facebook", share.REDDIT: "Reddit", share.BLUESKY: "Bluesky",
                share.MASTODON: "Mastodon"}[network]
        if network == share.FACEBOOK:
            how = self.tr("Opens Facebook; the post text and the info card are on the clipboard (Ctrl+V).")
        else:
            how = self.tr("Opens a new {network} post with the text; the info card is on the clipboard (Ctrl+V).") \
                .format(network=name)
        return how + " " + self.tr("A folder opens with the info card, the images, other files and a video "
                                   "of the recording (a slideshow of the card and images) to drag into the post.")

    def mastodon_server(self) -> str:
        server = self.store.get_setting(share.MASTODON_SETTING, "").strip()
        if not server:
            server = self.ask_mastodon_server()
            if server:
                self.store.set_setting(share.MASTODON_SETTING, server)
        return server

    def ask_mastodon_server(self) -> str:
        text, ok = QInputDialog.getText(self, self.tr("Mastodon server"),
                                        self.tr("Your Mastodon server (e.g. mastodon.social, mastodon.radio):"))
        return text.strip() if ok else ""

    def share_report(self, network: str) -> share.ShareKit | None:
        """Open the network's post with the text, the info card on the clipboard and the upload folder."""
        if self.panel.mode == EDITING and self.panel.dirty and not self.save():
            return None
        listening_id = self.email_listening_id()
        found = entry_for(self.store, listening_id) if listening_id is not None else None
        if found is None:
            self.notify(self.tr("Show or save a listening first."))
            return None
        server = ""
        if network == share.MASTODON:
            server = self.mastodon_server()
            if not server:
                return None
        entry, operator = found
        station = self.book.find(entry.listening.station)
        name = station.name if station else ""
        text = share.post_text(entry, operator, network, name)
        url = share.share_url(network, text, share.post_title(entry, name), server)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            kit = share.prepare(entry, self.data_dir, lambda path: paint_card(path, entry, operator, name))
        finally:
            QApplication.restoreOverrideCursor()
        mime = QMimeData()
        if kit.images:
            image = QImage(str(kit.images[0]))
            if not image.isNull():
                mime.setImageData(image)
        if network == share.FACEBOOK:
            mime.setText(text)
        (kit.folder / "post.txt").write_text(text + "\n", encoding="utf-8")
        QApplication.clipboard().setMimeData(mime)
        self.open_url(QUrl(url))
        self.open_url(QUrl.fromLocalFile(str(kit.folder)))
        message = self.tr("Post opened in the browser: Ctrl+V pastes the info card; "
                          "drag the rest from the folder.")
        if kit.video_error:
            message += " " + self.tr("No video: {error}").format(error=kit.video_error)
        self.notify(message)
        return kit

    def open_url(self, url: QUrl) -> bool:
        return QDesktopServices.openUrl(url)

    def search_for_it(self) -> str:
        """Search for it (IDEA.md §4.3): the browser opens a web search through ``xdg-open``."""
        hz = self.panel.freq.frequency_hz()
        if hz <= 0:
            self.notify(self.tr("Tune a frequency first."))
            return ""
        loc_id = self.panel.location.current_id()
        loc = self.store.get_item("location", loc_id) if loc_id else None
        place = web_search.place_of(loc["city"], loc["country"]) if loc else ""
        period = web_search.day_or_night(self.now(), web_search.grid_longitude(loc["grid_locator"] or "")
                                         if loc else None)
        text = web_search.search_text(hz, band_for(hz, self.panel.region), self.panel.modulation.value(),
                                      self.panel.language.value(), period, place)
        url = web_search.search_url(text)
        opened = shutil.which("xdg-open") is not None and self.start_detached(["xdg-open", url])
        if not opened:
            opened = self.open_url(QUrl(url))
        self.notify(self.tr("Searching the web for “{text}”").format(text=text) if opened
                    else self.tr("Could not open the browser."))
        return url

    def start_detached(self, argv: list[str]) -> bool:
        from PySide6.QtCore import QProcess
        ok, _pid = QProcess.startDetached(argv[0], argv[1:])
        return ok

    def view_listening_force(self, listening_id: int) -> None:
        self.panel.source = None
        self.view_listening(listening_id)

    def force_new_session(self) -> None:
        if not self.confirm_leave():
            return
        sid = self.sessions.force_new_session(self.current_equipment(), self.now())
        session = self.store.get_session(sid)
        self.enter_new()
        self.reload_tree()
        self.tree.reveal_session(sid)
        self.notify(self.tr("New {session}").format(session=self.tree.session_label(session.started_utc)))

    # -- auto-fill --------------------------------------------------------------------
    def _auto_fill(self, freq_hz: int) -> None:
        if self.panel.mode != NEW or freq_hz <= 0:
            return
        self.panel.station.set_auto(self.suggestions.station_for(freq_hz))
        candidates = self.suggestions.stations_near(freq_hz)
        self.panel.station.set_candidates(candidates)
        tol = self.store.get_int_setting("station_tolerance_khz", 5)
        if candidates:
            latest = max(c.last_utc for c in candidates)
            text = (self.tr("1 previous within ±{tol} kHz · latest {date}") if len(candidates) == 1
                    else self.tr("{n} previous within ±{tol} kHz · latest {date}"))
            self.panel.station_hint.setText(
                text.format(n=len(candidates), tol=tol, date=latest.strftime("%Y-%m-%d")))
        else:
            self.panel.station_hint.setText(self.tr("none within ±{tol} kHz").format(tol=tol))
        self.panel.suggest_mode(self.suggestions.mode_for(freq_hz))
        self.refresh_eibi()

    # -- save -------------------------------------------------------------------------
    def _ask(self, text: str, accept_text: str, cancel_default: bool = True) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(text)
        ok = box.addButton(accept_text, QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel if cancel_default else ok)
        box.exec()
        return box.clickedButton() is ok

    def ask_reuse_comment(self) -> bool:
        """Viewing → save with unchanged comments: [Reuse] [Edit]. True = reuse."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(self.tr("Reuse the previous comment?"))
        reuse = box.addButton(self.tr("Reuse"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("Edit"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(reuse)
        box.exec()
        return box.clickedButton() is reuse

    def save(self) -> bool:
        panel = self.panel
        freq = panel.freq.frequency_hz()
        if freq <= 0:
            self.notify(self.tr("Enter a frequency first."))
            panel.freq.setFocus()
            return False
        try:
            values = panel.values()
        except ValueError:
            self.notify(self.tr("SINPO needs S, I, N and P (1–5), or none."))
            panel.sinpo.boxes[0].setFocus()
            return False
        if self.recorder.recording:
            self.recorder.stop()  # the recording so far is saved with the listening
        panel.station.confirm()
        now = self.now()

        if panel.mode == EDITING and panel.source:
            self.sessions.edit_listening(panel.source.id, now, freq_hz=freq, **values)
            saved_id = panel.source.id
            self._commit_pending(saved_id)
            self.panel.dirty = False
            self.reload_tree()
            self.view_listening_force(saved_id)
            self.notify(self.tr("Updated · {khz} kHz · {band}").format(
                khz=format_khz(freq), band=band_for(freq, self.store.itu_region).label))
            return True

        values["listened_s"] = self.listened_seconds()  # new listening: from tuning in until now
        if panel.mode == VIEWING and panel.source:
            if values["comments"] and values["comments"] == panel.source.comments.rstrip():
                if not self.ask_reuse_comment():
                    panel.comments.setFocus()
                    return False
            values["copied_from_id"] = panel.source.id

        result = self.sessions.save_new_listening(freq, self.current_equipment(), now, **values)
        self._commit_pending(result.listening_id)
        self._last_saved_id = result.listening_id
        self.panel.dirty = False
        band = band_for(freq, self.store.itu_region).label
        message = self.tr("Saved · {khz} kHz · {band}").format(khz=format_khz(freq), band=band)
        if result.new_session:
            session = self.store.get_session(result.session_id)
            message += " · " + self.tr("New {session}").format(session=self.tree.session_label(session.started_utc))
        self._refresh_equipment_lists()
        self.reload_tree()
        self.tree.reveal_session(result.session_id)
        self.tree.select_listening(result.listening_id)
        self.enter_new()
        self.notify(message)
        return True

    # -- delete -----------------------------------------------------------------------
    def plan_for(self, key: NodeKey) -> DeletionPlan:
        return {
            YEAR: lambda: self.deleter.plan_year(key.year),
            MONTH: lambda: self.deleter.plan_month(key.year, key.month),
            SESSION: lambda: self.deleter.plan_session(key.session_id),
            BAND: lambda: self.deleter.plan_band(key.session_id, key.band),
            LISTENING: lambda: self.deleter.plan_listening(key.listening_id),
        }[key.kind]()

    def describe_plan(self, plan: DeletionPlan) -> str:
        s = plan.summary()
        forms = {
            "sessions": (self.tr("{n} session"), self.tr("{n} sessions")),
            "listenings": (self.tr("{n} listening"), self.tr("{n} listenings")),
            "recordings": (self.tr("{n} recording"), self.tr("{n} recordings")),
            "images": (self.tr("{n} image"), self.tr("{n} images")),
            "files": (self.tr("{n} file"), self.tr("{n} files")),
        }
        parts = [forms[k][0 if n == 1 else 1].format(n=n) for k, n in s.items() if n]
        return ", ".join(parts)

    def confirm_delete(self, plan: DeletionPlan) -> bool:
        text = self.tr("This will delete {what}.").format(what=self.describe_plan(plan))
        if plan.recordings or plan.images or plan.files:
            text += "\n" + self.tr("Attached files go to the system trash.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(self.tr("Delete"))
        box.setText(text)
        delete = box.addButton(self.tr("Delete"), QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is delete

    def merge_sessions(self, option: MergeOption) -> bool:
        """Join an interrupted session with its neighbour (tree menu); the earlier one stays."""
        if not option.possible:
            return False
        tree = self.tree
        earlier, later = self.store.get_session(option.earlier_id), self.store.get_session(option.later_id)
        n_earlier, n_later = self.store.session_span(earlier.id)[2], self.store.session_span(later.id)[2]
        def count(n: int) -> str:
            return self.tr("1 listening") if n == 1 else self.tr("{n} listenings").format(n=n)

        box = QMessageBox(QMessageBox.Icon.Question, self.tr("Merge sessions"), self.tr(
            "Merge {later} ({n_later}) into {earlier} ({n_earlier})?\n\n"
            "They are {gap} apart. The merged session keeps the start of {earlier}; this cannot be undone."
        ).format(earlier=tree.session_label(earlier.started_utc), later=tree.session_label(later.started_utc),
                 n_earlier=count(n_earlier), n_later=count(n_later), gap=gap_text(option.gap)), parent=self)
        merge = box.addButton(self.tr("Merge"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(merge)
        box.exec()
        if box.clickedButton() is not merge:
            return False
        kept = merge_sessions(self.store, option)
        if self.panel.source and self.panel.source.session_id == option.later_id:
            self.panel.source = self.store.get_listening(self.panel.source.id)  # now in the merged session
        self.reload_tree()
        self.tree.select_session(kept)
        self._refresh_strip()
        self.notify(self.tr("Sessions merged: {session}, {count}.").format(
            session=tree.session_label(earlier.started_utc), count=count(n_earlier + n_later)))
        return True

    def delete_node(self, key: NodeKey) -> None:
        plan = self.plan_for(key)
        if plan.empty or not self.confirm_delete(plan):
            return
        loaded = self.panel.source.id if self.panel.source else None
        result = self.deleter.execute(plan)
        if loaded is not None and loaded in plan.listening_ids:
            self.panel.dirty = False
            self.enter_new()
        self.reload_tree()
        self.notify(self.tr("Deleted {what}.").format(what=self.describe_plan(plan)))
        if result.not_trashed:
            QMessageBox.warning(self, self.tr("Trash"), self.tr(
                "These files could not be moved to the trash and were left in the data folder:\n{files}"
            ).format(files="\n".join(result.not_trashed)))

    # -- about ------------------------------------------------------------------------
    def about_text(self) -> str:
        from swl_notes import __url__, __version__

        return self.tr(
            "<h3>SWL Notes {version}</h3>"
            "<p>Shortwave listening logbook.</p>"
            "<p><b>Help:</b> the user guide is on the project wiki<br>"
            "<a href=\"{home}/wiki\">{home}/wiki</a></p>"
            "<p>Idea and initial realization: Pavel Milanes, CO7WT "
            "&lt;<a href=\"mailto:pavelmc@gmail.com\">pavelmc@gmail.com</a>&gt;.<br>"
            "Contributors: see <a href=\"{home}/blob/main/AUTHORS.md\">AUTHORS.md</a>.<br>"
            "<a href=\"{home}\">{home}</a></p>"
            "<p>Data folder:<br><a href=\"{url}\">{folder}</a></p>"
            "<p>Broadcast schedules: <a href=\"http://www.eibispace.de/\">EiBi</a> by Eike Bierwirth.<br>"
            "CAT control: <a href=\"https://hamlib.github.io/\">Hamlib</a> (receive only).</p>"
            "<p>License: GPL-3.0-or-later.</p>"
        ).format(version=__version__, home=__url__, folder=html.escape(str(self.data_dir)),
                 url=QUrl.fromLocalFile(str(self.data_dir)).toString())

    def show_about(self) -> None:
        QMessageBox.about(self, self.tr("About SWL Notes"), self.about_text())

    # -- persistence ------------------------------------------------------------------
    def _restore_geometry(self) -> None:
        geometry = self.store.get_setting("window_geometry")
        if geometry:
            self.restoreGeometry(QByteArray.fromBase64(geometry.encode()))
        else:
            self.resize(1280, 820)
        splitter = self.store.get_setting("splitter_state")
        if splitter:
            self.splitter.restoreState(QByteArray.fromBase64(splitter.encode()))

    def save_state(self) -> None:
        self.store.set_setting("window_geometry", bytes(self.saveGeometry().toBase64()).decode())
        self.store.set_setting("splitter_state", bytes(self.splitter.saveState().toBase64()).decode())
        self.tree.save_state()

    def _theme_changed(self, *_args) -> None:
        self._refresh_strip()
        self.panel.comments.highlighter.rehighlight()

    def changeEvent(self, event) -> None:  # noqa: N802
        # Theme changed (desktop switch with "system", or a new setting): repaint our own colours.
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange) and hasattr(self, "panel"):
            self._theme_changed()
        super().changeEvent(event)

    # -- attachments ------------------------------------------------------------------
    def _refresh_audio_inputs(self) -> None:
        devices = [(d.description(), bytes(d.id()).decode(errors="replace")) for d in QMediaDevices.audioInputs()]
        if pipewire.available():  # IDEA.md §7.3: GQRX's own output, not the whole desktop's sound
            devices.append((gqrx_input_label(), pipewire.PipeWireStream(pipewire.GQRX_NODE).id))
        self.panel.set_audio_inputs(devices, self.store.get_setting("audio_input", "") or "")

    def _remember_audio(self) -> None:
        self.store.set_setting("audio_input", self.panel.audio.currentData() or "")

    def _input_device(self):
        wanted = self.panel.audio.currentData() or ""
        stream = pipewire.stream_from_id(wanted)
        if stream is not None:
            return stream
        for dev in QMediaDevices.audioInputs():
            if wanted and bytes(dev.id()).decode(errors="replace") == wanted:
                return dev
        return QMediaDevices.defaultAudioInput()

    def _load_attachments(self, listening_id: int) -> None:
        self.panel.saved = self.store.attachments(listening_id)
        self.panel.show_attachments(self.data_dir)
        self._update_transport()

    def _recover_pending(self) -> None:
        renamed = self.attachment_service.rename_old_recordings()  # IDEA.md §8.1, once per old file
        if renamed:
            self.notify(self.tr("{n} recordings renamed to the new readable names.").format(n=len(renamed)))
        found = self.attachment_service.recover_pending()
        if found:
            self.panel.add_pending(found, self.data_dir)
            self._refresh_strip()
            self.notify(self.tr("Recovered {n} unsaved attachments from the last session: save or discard them.")
                        .format(n=len(found)))

    def _commit_pending(self, listening_id: int) -> None:
        if not self.panel.pending:
            return
        try:
            self.attachment_service.commit(listening_id, self.panel.pending)
        except OSError as exc:
            QMessageBox.warning(self, self.tr("Attachments"), self.tr(
                "The attachments could not be moved into the data folder: {error}\n"
                "They stay in multimedia/.pending and will be offered again.").format(error=exc))
            return
        self.panel.pending = []

    def _drop_pending(self) -> None:
        if self.panel.pending:
            self.player.stop()
            failed = self.attachment_service.discard(self.panel.pending)
            if failed:
                self.notify(self.tr("{n} files could not be moved to the trash.").format(n=len(failed)))
            self.panel.pending = []

    def _pending_trash_text(self) -> str:
        n = len(self.panel.pending)
        if n == 1:
            return self.tr("Its new attachment goes to the trash.")
        return self.tr("Its {n} new attachments go to the trash.").format(n=n)

    def confirm_stop_recording(self) -> bool:
        """A recording in progress: ask before leaving the listening (it is kept as an attachment)."""
        if not self.recorder.recording:
            return True
        if not self._ask(self.tr("A recording is in progress. Stop it?"), self.tr("Stop recording"),
                         cancel_default=False):
            return False
        self.recorder.stop()
        return True

    def record_toggle(self) -> None:
        if self.recorder.recording:
            self.recorder.stop()
            return
        self.player.stop()
        max_s = self.store.get_int_setting("rec_max_seconds", 120)
        rate = self.store.get_int_setting("rec_sample_rate", 24000)
        path = self.attachment_service.new_recording_path()
        try:
            self.recorder.start(path, self._input_device(), max_seconds=max_s, target_rate=rate)
        except RuntimeError as exc:
            self._discard_file(path)
            self.notify(self.tr("Cannot record: {error}").format(error=exc))
            return
        self._update_transport()

    @staticmethod
    def _discard_file(path: str | Path) -> None:
        """Delete an empty or failed recording; a file still locked on Windows is left for later."""
        from swl_notes import system

        with contextlib.suppress(OSError):
            system.unlink(path)

    def _recording_finished(self, path: str, seconds: float) -> None:
        plan = self.recorder.plan
        max_s = self.recorder.max_seconds
        if seconds <= 0.05:  # stopped before any audio arrived
            self._discard_file(path)
            self._update_transport()
            return
        normalized = ""
        if self.store.get_setting("rec_normalize", "0") == "1":
            try:
                gain = normalize_flac(path)
            except (OSError, RuntimeError) as exc:  # soundfile raises RuntimeError subclasses
                self.notify(self.tr("Could not normalize the recording: {error}").format(error=exc))
            else:
                if gain is not None:
                    normalized = " · " + self.tr("normalized {gain} dB").format(gain=f"{gain:+.1f}")
        pending = self.attachment_service.recording_done(Path(path), seconds, plan.target if plan else None)
        self.panel.add_pending([pending], self.data_dir)
        self._refresh_strip()
        if seconds >= max_s - 0.05:
            self.notify(self.tr("Recording stopped at the maximum length ({max}).").format(max=mmss(max_s))
                        + normalized)
        else:
            self.notify(self.tr("Recording added · {length}").format(length=mmss(seconds)) + normalized)
        self._update_transport()

    def _play_target(self):
        """The selected recording, else the last one."""
        current = self.panel.attachments.list.current_entry()
        if current is not None and current.kind == "audio":
            return current
        audio = [e for e in self.panel.attachments.list.entries if e.kind == "audio"]
        return audio[-1] if audio else None

    def recordings_menu(self) -> QMenu:
        """Right click on Record / Play: this listening's recordings; picking one plays it."""
        menu = QMenu(self)
        audio = [e for e in self.panel.attachments.list.entries if e.kind == "audio"]
        playing = self._playing_entry.path if self.player.playing and self._playing_entry else None
        for entry in audio:
            title = self.panel.attachments.list.title(entry)
            text = f"{title} · {mmss(entry.duration_s)} · {hhmm_z(entry.created_utc)}"
            action = menu.addAction(text, lambda e=entry: self.play_entry(e))
            action.setCheckable(True)
            action.setChecked(entry.path == playing)
        if not audio:
            menu.addAction(self.tr("No recordings yet")).setEnabled(False)
        menu.addSeparator()
        if self.player.playing:
            menu.addAction(self.tr("Stop playback"), self.player.stop)
        menu.addAction(self.tr("Stop recording  (Ctrl+R)") if self.recorder.recording
                       else self.tr("New recording  (Ctrl+R)"), self.record_toggle)
        return menu

    def _show_recordings_menu(self, global_pos) -> None:
        self.recordings_menu().exec(global_pos)

    def play_toggle(self) -> None:
        if self.player.playing:
            self.player.stop()
            return
        entry = self._play_target()
        if entry is None:
            self.notify(self.tr("No recording to play."))
            return
        self.play_entry(entry)

    def play_entry(self, entry) -> None:
        if self.recorder.recording:
            self.notify(self.tr("Stop the recording first."))
            return
        self._playing_entry = entry
        self.player.play(entry.path, self.store.get_setting("audio_output", "") or None)
        self._update_transport()

    def _update_transport(self) -> None:
        rec, play = self.panel.record_button, self.panel.play_button
        if self.recorder.recording and self.recorder.writer is not None:
            done = self.recorder.writer.seconds
            rec.show_state(f"{mmss(done)} / {mmss(self.recorder.max_seconds)}", self.tr("Stop"),
                           done / max(1.0, self.recorder.max_seconds), active=True)
        else:
            rec.show_state("", self.tr("Record"))
        if self.player.playing:
            entry = self._playing_entry
            total = entry.duration_s if entry else None
            pos = self.player.player.position() / 1000
            play.show_state(f"{mmss(pos)} / {mmss(total)}", self.tr("Stop"),
                            pos / total if total else None, active=True)
            play.button.setEnabled(True)
        else:
            target = self._play_target()
            play.button.setEnabled(target is not None)
            detail = f"#{target.number} · {mmss(target.duration_s)}" if target else self.tr("no recording")
            play.show_state(self.tr("Play"), detail)

    def add_images(self) -> None:
        self._pick_files(self.tr("Add images"), image_first=True)

    def add_files(self) -> None:
        self._pick_files(self.tr("Add files"), image_first=False)

    def _pick_files(self, title: str, image_first: bool) -> None:
        images = self.tr("Images (*.png *.jpg *.jpeg *.webp *.gif *.bmp *.tif *.tiff)")
        everything = self.tr("All files (*)")
        filters = f"{images};;{everything}" if image_first else f"{everything};;{images}"
        files, _ = QFileDialog.getOpenFileNames(self, title, str(Path.home()), filters)
        self.add_image_files([Path(f) for f in files])

    def add_image_files(self, paths: list[Path]) -> None:
        """Attach files from the PC (any type; images and audio get a thumbnail or playback)."""
        added = []
        for path in paths:
            try:
                added.append(self.attachment_service.add_file(path))
            except (OSError, ValueError) as exc:
                self.notify(str(exc))
        if added:
            self.panel.add_pending(added, self.data_dir)
            self._refresh_strip()
            self._update_transport()
            if len(added) > 1:
                self.notify(self.tr("{n} attachments added").format(n=len(added)))
            elif added[0].kind == "image":
                self.notify(self.tr("Image added"))
            else:
                self.notify(self.tr("Attachment added · {name}").format(name=added[0].label))

    def images_from_mime(self, mime) -> None:
        """Dropped or pasted content: files first (a copy in the file manager), else image data."""
        paths = file_urls(mime)
        if paths:
            self.add_image_files(paths)
        elif mime.hasImage():
            self.add_image_data(mime.imageData())

    def add_image_data(self, image) -> None:
        image = QImage(image)
        if image.isNull():
            return
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        buffer.close()
        label = self.tr("Pasted image {time}").format(time=hhmm_z(self.now()))
        pending = self.attachment_service.add_image_bytes(bytes(data.data()), ".png", label)
        self.panel.add_pending([pending], self.data_dir)
        self._refresh_strip()
        self.notify(self.tr("Image added"))

    def paste_image(self) -> None:
        mime = QApplication.clipboard().mimeData()
        if has_attachable(mime):
            self.images_from_mime(mime)
        else:
            self.notify(self.tr("The clipboard has no image or file to attach."))

    def open_entry(self, entry) -> None:
        if entry.kind == "audio":
            self.play_entry(entry)
        else:  # images and other files: the system's application
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(entry.path)))

    def open_entry_folder(self, entry) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(entry.path.parent)))

    def rename_entry(self, entry) -> None:
        current = entry.label or self.panel.attachments.list.title(entry)
        text, ok = QInputDialog.getText(self, self.tr("Rename attachment"), self.tr("Name shown in the list:"),
                                        text=current)
        if ok:
            self.set_entry_label(entry, text)

    def set_entry_label(self, entry, text: str) -> None:
        label = text.strip() or None
        if entry.saved:
            self.attachment_service.rename(entry.attachment.id, label)
            self.panel.saved = self.store.attachments(entry.attachment.listening_id)
        else:
            entry.pending.label = label
        self.panel.show_attachments(self.data_dir)

    def delete_entry(self, entry) -> None:
        if self.player.playing and self._playing_entry is not None and self._playing_entry.path == entry.path:
            self.player.stop()
        if not entry.saved:
            if self._ask(self.tr("Remove this unsaved attachment? The file goes to the trash."), self.tr("Remove")):
                self.attachment_service.discard([entry.pending])
                self.panel.pending.remove(entry.pending)
                self.panel.show_attachments(self.data_dir)
                self._update_transport()
            return
        plan = self.attachment_service.plan_delete(entry.attachment.id)
        if not self.confirm_delete(plan):
            return
        result = self.attachment_service.delete(plan)
        if result.not_trashed:
            self.notify(self.tr("{n} files could not be moved to the trash.").format(n=len(result.not_trashed)))
        self._load_attachments(entry.attachment.listening_id)
        self.reload_tree()

    # -- EiBi (IDEA.md §5.5) ----------------------------------------------------------
    def refresh_eibi(self) -> None:
        """EiBi stations on the air at the panel's frequency: now, or at the listening's time."""
        panel = self.panel
        freq = panel.freq.frequency_hz()
        when = panel.source.created_utc if panel.mode != NEW and panel.source else self.now()
        schedule, matches = self.eibi.matches(freq, when)
        if not matches:
            panel.station.set_eibi([])
            return
        header = self.tr("EiBi {season} · {khz} kHz · {time}").format(
            season=schedule.season_code, khz=format_khz(freq), time=hhmm_z(when))
        panel.station.set_eibi(eibi_items(matches, self.eibi.codes, QLocale(self.language)), header)

    def _eibi_updated(self, result) -> None:
        if result.changed and result.season is not None:
            self.notify(self.tr("EiBi {season} schedule updated").format(season=result.season.code))
            self.refresh_eibi()
            self.refresh_dial()

    # -- export (IDEA.md §6) ----------------------------------------------------------
    def export_scope(self, key=None) -> Scope:
        """The tree node's scope; a listening (or nothing) → its session, else the latest one."""
        key = key if key is not None else self.tree.current_key()
        if key is not None and key.kind == LISTENING:
            lst = self.store.get_listening(key.listening_id)
            return Scope(EXPORT_SESSION, session_id=lst.session_id) if lst else Scope()
        if key is not None:
            return scope_for_key(key)
        sessions = self.store.sessions()
        return Scope(EXPORT_SESSION, session_id=sessions[-1].id) if sessions else Scope()

    def make_export_dialog(self, key=None) -> ExportDialog:
        return ExportDialog(self.store, self.data_dir, self.language, self.export_scope(key),
                            needle=self.tree.search.text(), clock=self.now, parent=self)

    def open_export(self, key=None) -> ExportResult | None:
        dialog = self.make_export_dialog(key)
        if dialog.exec() != ExportDialog.DialogCode.Accepted or dialog.result is None:
            return None
        result = dialog.result
        message = self.tr("Exported {n} listenings to {name}").format(n=result.listenings, name=result.path.name)
        if result.missing:
            message += " · " + self.tr("{n} attachment files were missing").format(n=len(result.missing))
        self.notify(message)
        return result

    # -- CAT ------------------------------------------------------------------------
    def update_cat(self) -> None:
        """Follow the radio in use (the remembered one): start, restart or stop the CAT link."""
        radio_id = self.current_equipment().radio_id
        row = self.store.get_item("radio", radio_id) if radio_id is not None else None
        if row is None or not row["has_cat"] or row["archived"]:
            self.cat_radio_id, self.cat_radio_name = None, row["name"] if row else ""
            if self.cat.cfg is not None:
                self.cat.stop()
            self._cat_state(OFF, "")
            return
        cfg = cat_config_from_row(row)
        if radio_id == self.cat_radio_id and cfg == self.cat.cfg and self.cat.state != OFF:
            return
        self.cat_radio_id, self.cat_radio_name = radio_id, row["name"]
        self.cat.start(cfg)

    def _cat_state(self, state: str, detail: str) -> None:
        radio = self.cat_radio_name
        self.panel.set_cat_state(state if self.cat_radio_id is not None else OFF, detail, radio)
        texts = {
            CONNECTING: self.tr("CAT: connecting to {radio}…"),
            CONNECTED: self.tr("CAT: {radio}"),
            ERROR: self.tr("CAT: error with {radio}"),
        }
        self.cat_status.setText(texts.get(state, "").format(radio=radio) if self.cat_radio_id is not None else "")
        if state == ERROR and detail:
            self.notify(self.tr("CAT error with {radio}: {detail}").format(radio=radio, detail=detail))
        self._update_meter()

    def _update_meter(self) -> None:
        if self.cat.connected and self.cat.strength:
            if not self.panel.smeter.available:
                self.panel.smeter.set_available(True)
        elif self.cat.connected:
            self.panel.smeter.set_available(False, self.tr("{radio} does not report its signal level by CAT.").format(
                radio=self.cat_radio_name))
        else:
            self.panel.smeter.set_available(False)

    def _cat_follows_panel(self) -> bool:
        # Editing an old listening is decoupled from the radio (it was tuned when loaded).
        return self.cat.connected and self.panel.mode != EDITING

    def _radio_frequency(self, hz: int) -> None:
        if self._cat_follows_panel():
            self.panel.apply_radio_frequency(hz)

    def _radio_mode(self, mode: str) -> None:
        if self._cat_follows_panel():
            self.panel.apply_radio_mode(mode)

    def _radio_level(self, db: float) -> None:
        if self.panel.smeter.available:
            self.panel.smeter.add_level(db)

    def _user_frequency(self, hz: int) -> None:
        if self._cat_follows_panel():
            self.cat.request_frequency(hz)

    def _user_mode(self, mode: str) -> None:
        if self._cat_follows_panel() and mode:
            self.cat.request_mode(mode)

    def _tune_to(self, lst: Listening) -> None:
        """Loading a listening tunes the radio to its frequency and mode (IDEA.md §4.3)."""
        if self.cat.connected:
            self.cat.tune(lst.freq_hz, lst.mode or "")

    # -- settings and first run -----------------------------------------------------
    def run_first_run_wizard(self) -> None:
        if not needs_first_run(self.store):
            return
        wizard = FirstRunWizard(self.store, self.languages, self)
        if wizard.exec():
            self.panel.region = self.store.itu_region
            self._refresh_equipment_lists()
            self._restore_equipment()
            self.update_cat()
            if self.store.get_operator()["ui_language"] != self.language:
                self.offer_restart()

    def open_settings(self, tab: int | None = None) -> SettingsResult | None:
        if not self.confirm_stop_recording():
            return None
        # The settings test may need the serial port: release it while the dialog is open.
        self.cat.stop()
        self.cat_radio_id = None
        dialog = SettingsDialog(self.store, self.data_dir, self.languages, default_languages(), self, eibi=self.eibi)
        if tab is not None:
            dialog.tabs.setCurrentIndex(tab)
        results: list[SettingsResult] = []
        dialog.applied.connect(results.append)
        dialog.exec()
        result = results[0] if results else None
        if result is not None:
            self.apply_settings(result)
        self.update_cat()
        return result

    def apply_settings(self, result: SettingsResult) -> None:
        self.panel.region = self.store.itu_region
        self._refresh_equipment_lists()
        self._restore_equipment()
        if self.panel.source is None:
            self.panel._on_frequency(self.panel.freq.frequency_hz())  # band label in the new region
        if result.region_changed:
            self.reload_tree()
            n = result.bands_recalculated
            text = (self.tr("ITU region changed · band recalculated in {n} listening") if n == 1
                    else self.tr("ITU region changed · band recalculated in {n} listenings"))
            self.notify(text.format(n=n))
        self.refresh_dial()  # the history days or the region may have changed
        if result.language_changed:
            self.offer_restart()

    def offer_restart(self) -> None:
        box = QMessageBox(QMessageBox.Icon.Information, self.tr("Interface language"),
                          self.tr("The new language is used when SWL Notes restarts."), parent=self)
        now = box.addButton(self.tr("Restart now"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("Later"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is now and self.confirm_leave():
            self.panel.dirty = False
            self.restart_application()

    def restart_application(self) -> None:
        from PySide6.QtCore import QProcess

        from swl_notes.system import restart_argv

        self.close()
        QProcess.startDetached(*restart_argv())

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self.confirm_leave():
            event.ignore()
            return
        self.save_state()
        self.shutdown()
        event.accept()

    def shutdown(self) -> None:
        """Stop timers so nothing touches the database after the window is gone."""
        if getattr(self, "_shut_down", False):
            return
        self._shut_down = True
        for timer in (self.minute_timer, self.clock_timer, self.panel.auto_timer, self.eibi_timer):
            timer.stop()
        if self.recorder.recording:
            self.recorder.stop()  # kept in multimedia/.pending, offered again next time
        self.player.stop()
        self.cat.shutdown()
        try:
            theme.notifier.changed.disconnect(self._theme_changed)
        except (RuntimeError, TypeError):
            pass
