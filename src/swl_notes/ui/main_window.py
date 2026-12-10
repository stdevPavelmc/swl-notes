# SPDX-License-Identifier: GPL-3.0-or-later
"""Main window: toolbar, session tree, listening panel and status bar (IDEA.md §4.2–§4.4)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import QLabel, QMainWindow, QMessageBox, QSplitter, QToolBar

from swl_notes.cat.config import cat_config_from_row
from swl_notes.cat.controller import CONNECTED, CONNECTING, ERROR, OFF, CatController
from swl_notes.db.store import Listening, Store
from swl_notes.domain.bands import band_for
from swl_notes.domain.deletion import DeletionPlan, DeletionService
from swl_notes.domain.formats import format_khz, hhmm_z, utc_now
from swl_notes.domain.sessions import Equipment, SessionService
from swl_notes.domain.suggestions import Suggestions
from swl_notes.paths import PERSONAL_DICT_NAME
from swl_notes.ui import theme
from swl_notes.ui.fields import default_languages
from swl_notes.ui.settings.dialog import SettingsDialog, SettingsResult, suggested_languages
from swl_notes.ui.settings.wizard import FirstRunWizard, needs_first_run
from swl_notes.ui.listening_panel import EDITING, NEW, VIEWING, ListeningPanel
from swl_notes.ui.session_tree import BAND, LISTENING, MONTH, SESSION, YEAR, NodeKey, SessionTree
from swl_notes.ui.spell import SpellChecker

STATUS_TIMEOUT_MS = 8000


class MainWindow(QMainWindow):
    def __init__(self, store: Store, data_dir: Path, language: str = "en", clock=utc_now,
                 languages: list[str] | None = None, cat: CatController | None = None) -> None:
        super().__init__()
        self.store = store
        self.language = language
        self.languages = languages or ["en", "es"]  # interface languages offered in ⚙
        self.cat = cat if cat is not None else CatController(self)
        self.cat_radio_id: int | None = None
        self.cat_radio_name = ""
        self.data_dir = Path(data_dir)
        self.clock = clock
        self.sessions = SessionService(store, clock)
        self.suggestions = Suggestions(store)
        self.deleter = DeletionService(store, self.data_dir)
        self.setWindowTitle(self.tr("SWL Notes"))
        theme.apply_theme(store.get_setting("theme", theme.THEME_SYSTEM))

        self.checker = SpellChecker(self.data_dir / PERSONAL_DICT_NAME)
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
        self.export_action.setEnabled(False)
        self.export_action.setToolTip(self.tr("Export arrives in a later version."))
        for act in (self.settings_action, self.new_session_action, self.export_action):
            bar.addAction(act)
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

    def _connect(self) -> None:
        self.new_session_action.triggered.connect(self.force_new_session)
        self.settings_action.triggered.connect(self.open_settings)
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
        self.panel.editRequested.connect(self.edit_loaded)
        self.panel.changed.connect(self._refresh_strip)
        self.panel.autoFillDue.connect(self._auto_fill)
        self.panel.candidateAccepted.connect(self.panel.apply_candidate)
        self.panel.equipmentChanged.connect(self._remember_equipment)
        self.tree.viewRequested.connect(self.view_listening)
        self.tree.editRequested.connect(self.edit_listening)
        self.tree.deleteRequested.connect(self.delete_node)
        theme.notifier.changed.connect(self._theme_changed)

    # -- helpers --------------------------------------------------------------------
    def now(self) -> datetime:
        return self.clock()

    def notify(self, text: str) -> None:
        self.statusBar().showMessage(text, STATUS_TIMEOUT_MS)

    def _tick_clock(self) -> None:
        self.clock_label.setText(self.now().strftime("%H:%M:%S UTC"))

    def _focus_search(self) -> None:
        self.tree.search.setFocus()
        self.tree.search.selectAll()

    def reload_tree(self, reveal: bool = False) -> None:
        status = self.sessions.status(self.now())
        active_id = status.session.id if status and status.active else None
        self.tree.reload(active_id)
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
                         remembered("last_antenna_id"), None)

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
        if not self.panel.dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(self.tr("Unsaved changes"))
        box.setText(self.tr("The current listening has unsaved changes."))
        box.setStandardButtons(QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                               | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        answer = box.exec()
        if answer == QMessageBox.StandardButton.Save:
            return self.save()
        return answer == QMessageBox.StandardButton.Discard

    def enter_new(self, keep_frequency: bool = True) -> None:
        self._restore_equipment()
        self.panel.set_mode(NEW)
        self.panel.clear_for_new(keep_frequency)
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
        self._tune_to(lst)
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
            self._tune_to(lst)
        self.panel.set_mode(EDITING)
        self.panel.dirty = False
        self._refresh_strip()
        self.panel.station.setFocus()
        return True

    def edit_loaded(self) -> None:
        if self.panel.mode == VIEWING and self.panel.source:
            self.edit_listening(self.panel.source.id)

    def discard(self) -> None:
        if self.panel.mode == EDITING and self.panel.source:
            src_id = self.panel.source.id
            self.panel.dirty = False
            self.view_listening_force(src_id)
            return
        if self.panel.mode == NEW and not self.panel.dirty:
            return
        if self.panel.mode == NEW and not self._ask(self.tr("Discard this listening?"),
                                                    self.tr("Discard")):
            return
        self.panel.dirty = False
        self.enter_new()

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
            self.notify(self.tr("SINPO needs all five digits (1–5), or none."))
            panel.sinpo.boxes[0].setFocus()
            return False
        panel.station.confirm()
        now = self.now()

        if panel.mode == EDITING and panel.source:
            self.sessions.edit_listening(panel.source.id, now, freq_hz=freq, **values)
            saved_id = panel.source.id
            self.panel.dirty = False
            self.reload_tree()
            self.view_listening_force(saved_id)
            self.notify(self.tr("Updated · {khz} kHz · {band}").format(
                khz=format_khz(freq), band=band_for(freq, self.store.itu_region).label))
            return True

        if panel.mode == VIEWING and panel.source:
            if values["comments"] and values["comments"] == panel.source.comments.rstrip():
                if not self.ask_reuse_comment():
                    panel.comments.setFocus()
                    return False
            values["copied_from_id"] = panel.source.id

        result = self.sessions.save_new_listening(freq, self.current_equipment(), now, **values)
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
        }
        parts = [forms[k][0 if n == 1 else 1].format(n=n) for k, n in s.items() if n]
        return ", ".join(parts)

    def confirm_delete(self, plan: DeletionPlan) -> bool:
        text = self.tr("This will delete {what}.").format(what=self.describe_plan(plan))
        if plan.recordings or plan.images:
            text += "\n" + self.tr("Recordings and images go to the system trash.")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(self.tr("Delete"))
        box.setText(text)
        delete = box.addButton(self.tr("Delete"), QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return box.clickedButton() is delete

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
        # The settings test may need the serial port: release it while the dialog is open.
        self.cat.stop()
        self.cat_radio_id = None
        dialog = SettingsDialog(self.store, self.data_dir, self.languages, default_languages(), self)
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
        import sys

        from PySide6.QtCore import QProcess

        self.close()
        QProcess.startDetached(sys.executable, sys.orig_argv[1:])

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
        for timer in (self.minute_timer, self.clock_timer, self.panel.auto_timer):
            timer.stop()
        self.cat.shutdown()
        try:
            theme.notifier.changed.disconnect(self._theme_changed)
        except (RuntimeError, TypeError):
            pass
