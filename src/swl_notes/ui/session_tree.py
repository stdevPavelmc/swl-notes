# SPDX-License-Identifier: GPL-3.0-or-later
"""Session tree: Year › Month › Session › Band › Frequency (IDEA.md §4.4)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from itertools import groupby

from PySide6.QtCore import QLocale, QModelIndex, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QAction, QFont, QKeySequence, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QLineEdit, QMenu, QTreeView, QVBoxLayout, QWidget

from swl_notes.cat.levels import format_s_meter
from swl_notes.db.store import Listening, Store
from swl_notes.domain.bands import band_by_code
from swl_notes.domain.formats import format_khz, hhmm_z, iso_minutes, listened_text
from swl_notes.domain.sessions import NEXT, OTHER_LOCATION, PREVIOUS, TOO_FAR, MergeOption, merge_option

KIND_ROLE = Qt.ItemDataRole.UserRole + 1
KEY_ROLE = Qt.ItemDataRole.UserRole + 2  # NodeKey
SEARCH_ROLE = Qt.ItemDataRole.UserRole + 3  # lower-case text the search matches (leaves only)

YEAR, MONTH, SESSION, BAND, LISTENING = "year", "month", "session", "band", "listening"
MERGE_KEYS = {PREVIOUS: "Ctrl+Shift+Up", NEXT: "Ctrl+Shift+Down"}  # on a selected session


def gap_text(gap) -> str:
    """``55 min`` / ``2 h 05 min``."""
    minutes = int(gap.total_seconds() // 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"


@dataclass(frozen=True)
class NodeKey:
    kind: str
    year: int = 0
    month: int = 0
    session_id: int = 0
    band: str = ""
    listening_id: int = 0

    def persist(self) -> str:
        return {
            YEAR: f"y{self.year}",
            MONTH: f"m{self.year}-{self.month:02d}",
            SESSION: f"s{self.session_id}",
            BAND: f"b{self.session_id}:{self.band}",
            LISTENING: f"l{self.listening_id}",
        }[self.kind]


class TreeFilter(QSortFilterProxyModel):
    """Search by station or kHz: matching frequencies are shown with their parents."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setRecursiveFilteringEnabled(True)
        self.needle = ""

    def set_needle(self, text: str) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt ≥ 6.10
            self.beginFilterChange()
            self.needle = text.strip().lower().replace(",", ".")
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        else:
            self.needle = text.strip().lower().replace(",", ".")
            self.invalidateFilter()

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:  # noqa: N802
        if not self.needle:
            return True
        index = self.sourceModel().index(row, 0, parent)
        haystack = index.data(SEARCH_ROLE)
        return bool(haystack) and self.needle in haystack


class SessionTree(QWidget):
    viewRequested = Signal(int)  # listening id
    editRequested = Signal(int)
    deleteRequested = Signal(object)  # NodeKey
    exportRequested = Signal(object)  # NodeKey
    mergeRequested = Signal(object)  # MergeOption

    def __init__(self, store: Store, language: str = "en", parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.locale = QLocale(language)
        self.active_session_id: int | None = None

        self.search = QLineEdit()
        self.search.setPlaceholderText(self.tr("Search station or kHz… (Ctrl+F)"))
        self.search.setClearButtonEnabled(True)
        self.model = QStandardItemModel(self)
        self.proxy = TreeFilter(self)
        self.proxy.setSourceModel(self.model)
        self.view = QTreeView()
        self.view.setModel(self.proxy)
        self.view.setHeaderHidden(True)
        self.view.setEditTriggers(QTreeView.EditTrigger.NoEditTriggers)
        self.view.setExpandsOnDoubleClick(False)
        self.view.setUniformRowHeights(True)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.search)
        layout.addWidget(self.view)

        self.search.textChanged.connect(self._on_search)
        self.view.clicked.connect(self._on_clicked)
        self.view.activated.connect(self._on_activated)  # Enter
        self.view.customContextMenuRequested.connect(self._context_menu)

        for seq, slot in ((QKeySequence(Qt.Key.Key_F2), self._edit_current),
                          (QKeySequence(QKeySequence.StandardKey.Delete), self._delete_current),
                          (QKeySequence(MERGE_KEYS[PREVIOUS]), lambda: self._merge_current(PREVIOUS)),
                          (QKeySequence(MERGE_KEYS[NEXT]), lambda: self._merge_current(NEXT))):
            act = QAction(self.view)
            act.setShortcut(seq)
            act.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            act.triggered.connect(slot)
            self.view.addAction(act)

    # -- building -----------------------------------------------------------------
    def month_name(self, month: int) -> str:
        name = self.locale.standaloneMonthName(month, QLocale.FormatType.LongFormat)
        return name[:1].upper() + name[1:]

    def session_label(self, started) -> str:
        return self.tr("Session d{day}, {time}").format(day=started.day, time=hhmm_z(started))

    def listening_label(self, lst: Listening, kinds: set[str]) -> str:
        icons = ("🎙" if "audio" in kinds else "") + ("🖼" if "image" in kinds else "") + (
            "📎" if "file" in kinds else "")
        text = f"{format_khz(lst.freq_hz)} - {lst.station}"
        return f"{text}   {icons}" if icons else text

    def _item(self, text: str, key: NodeKey, tooltip: str = "", search: str = "") -> QStandardItem:
        item = QStandardItem(text)
        item.setData(key.kind, KIND_ROLE)
        item.setData(key, KEY_ROLE)
        if tooltip:
            item.setToolTip(tooltip)
        if search:
            item.setData(search.lower(), SEARCH_ROLE)
        return item

    def reload(self, active_session_id: int | None = None) -> None:
        """Rebuild from the database, keeping expanded nodes, search and selection."""
        expanded = self.expanded_keys() if self.model.rowCount() else self._saved_expanded()
        selected = self.current_key()
        self.active_session_id = active_session_id
        self.model.clear()
        region = self.store.itu_region
        locations, radios, antennas = (self.store.names(t) for t in ("location", "radio", "antenna"))
        kinds = self.store.attachment_kinds()
        by_session: dict[int, list[Listening]] = {}
        for lst in self.store.listenings():
            by_session.setdefault(lst.session_id, []).append(lst)

        sessions = self.store.sessions()  # chronological
        for year, year_sessions in groupby(sessions, key=lambda s: s.started_utc.year):
            year_item = self._item(str(year), NodeKey(YEAR, year))
            self.model.appendRow(year_item)
            for month, month_sessions in groupby(year_sessions, key=lambda s: s.started_utc.month):
                month_item = self._item(self.month_name(month), NodeKey(MONTH, year, month))
                year_item.appendRow(month_item)
                for session in month_sessions:
                    listenings = by_session.get(session.id, [])
                    month_item.appendRow(self._session_item(session, listenings, kinds, region,
                                                            locations, radios, antennas))
        self.proxy.set_needle(self.search.text())
        self.restore_expanded(expanded)
        if selected:
            self.select_key(selected)

    def _session_item(self, session, listenings, kinds, region, locations, radios, antennas) -> QStandardItem:
        label = self.session_label(session.started_utc)
        active = session.id == self.active_session_id
        if active:
            label += "   · " + self.tr("active")
        tip = "\n".join(filter(None, [
            self.tr("Started {time} UTC").format(time=iso_minutes(session.started_utc)),
            self.tr("Location: {name}").format(name=locations.get(session.location_id, "—")),
            self.tr("Radio: {name}").format(name=radios.get(session.radio_id, "—")),
            self.tr("Antenna: {name}").format(name=antennas.get(session.antenna_id, "—")),
            self.tr("{count} listening(s)").format(count=len(listenings)),
        ]))
        item = self._item(label, NodeKey(SESSION, session.started_utc.year, session.started_utc.month,
                                         session.id), tip)
        if active:
            font = QFont(item.font())
            font.setBold(True)
            item.setFont(font)

        def band_low(code: str) -> int:
            try:
                return band_by_code(code, region).low_hz
            except KeyError:
                return 0

        by_band: dict[str, list[Listening]] = {}
        for lst in listenings:
            by_band.setdefault(lst.band, []).append(lst)
        for code in sorted(by_band, key=lambda c: (band_low(c), c)):
            try:
                band_label = band_by_code(code, region).label
            except KeyError:
                band_label = code
            band_item = self._item(band_label, NodeKey(BAND, session.started_utc.year, session.started_utc.month,
                                                      session.id, code))
            item.appendRow(band_item)
            for lst in sorted(by_band[code], key=lambda x: (x.freq_hz, x.created_utc, x.id)):
                band_item.appendRow(self._listening_item(session, lst, kinds.get(lst.id, set())))
        return item

    def _listening_item(self, session, lst: Listening, kinds: set[str]) -> QStandardItem:
        tip = [f"{hhmm_z(lst.created_utc)} · {lst.mode or '—'} · {lst.language or '—'}"]
        if lst.s_avg_db is not None:
            tip.append(self.tr("S-meter average {level}").format(level=format_s_meter(lst.s_avg_db)))
        if lst.sinpo:
            tip.append(f"SINPO {lst.sinpo}")
        if lst.listened_s is not None:
            tip.append(self.tr("Listened {time}").format(time=listened_text(lst.listened_s)))
        key = NodeKey(LISTENING, session.started_utc.year, session.started_utc.month, session.id,
                      lst.band, lst.id)
        search = f"{lst.station} {format_khz(lst.freq_hz)}"
        return self._item(self.listening_label(lst, kinds), key, "\n".join(tip), search)

    # -- expansion state ------------------------------------------------------------
    def _iter_items(self, parent: QStandardItem | None = None):
        parent = parent or self.model.invisibleRootItem()
        for row in range(parent.rowCount()):
            child = parent.child(row)
            yield child
            yield from self._iter_items(child)

    def expanded_keys(self) -> set[str]:
        keys = set()
        for item in self._iter_items():
            proxy_index = self.proxy.mapFromSource(item.index())
            if item.hasChildren() and proxy_index.isValid() and self.view.isExpanded(proxy_index):
                keys.add(item.data(KEY_ROLE).persist())
        return keys

    def restore_expanded(self, keys: set[str]) -> None:
        for item in self._iter_items():
            if item.hasChildren() and item.data(KEY_ROLE).persist() in keys:
                self.view.expand(self.proxy.mapFromSource(item.index()))

    def _saved_expanded(self) -> set[str]:
        try:
            return set(json.loads(self.store.get_setting("tree_expanded", "[]")))
        except ValueError:
            return set()

    def save_state(self) -> None:
        self.store.set_setting("tree_expanded", json.dumps(sorted(self.expanded_keys())))

    def reveal_session(self, session_id: int) -> None:
        """Expand the path down to a session (and its bands) and scroll to it."""
        for item in self._iter_items():
            key = item.data(KEY_ROLE)
            if key.kind == SESSION and key.session_id == session_id:
                index = self.proxy.mapFromSource(item.index())
                parent = index.parent()
                while parent.isValid():
                    self.view.expand(parent)
                    parent = parent.parent()
                self.view.expandRecursively(index)
                self.view.scrollTo(index)
                return

    # -- selection ----------------------------------------------------------------
    def current_key(self) -> NodeKey | None:
        index = self.view.currentIndex()
        return index.data(KEY_ROLE) if index.isValid() else None

    def select_key(self, key: NodeKey) -> bool:
        for item in self._iter_items():
            if item.data(KEY_ROLE) == key:
                index = self.proxy.mapFromSource(item.index())
                if index.isValid():
                    self.view.setCurrentIndex(index)
                    self.view.scrollTo(index)
                    return True
        return False

    def select_session(self, session_id: int) -> bool:
        self.reveal_session(session_id)
        for item in self._iter_items():
            key = item.data(KEY_ROLE)
            if key.kind == SESSION and key.session_id == session_id:
                return self.select_key(key)
        return False

    def select_listening(self, listening_id: int) -> bool:
        for item in self._iter_items():
            key = item.data(KEY_ROLE)
            if key.kind == LISTENING and key.listening_id == listening_id:
                return self.select_key(key)
        return False

    # -- interaction ----------------------------------------------------------------
    def _on_search(self, text: str) -> None:
        self.proxy.set_needle(text)
        if text.strip():
            self.view.expandAll()

    def _on_clicked(self, index: QModelIndex) -> None:
        key: NodeKey = index.data(KEY_ROLE)
        if key.kind == LISTENING:
            self.viewRequested.emit(key.listening_id)
        else:
            self.view.setExpanded(index, not self.view.isExpanded(index))

    def _on_activated(self, index: QModelIndex) -> None:
        key: NodeKey = index.data(KEY_ROLE)
        if key.kind == LISTENING:
            self.viewRequested.emit(key.listening_id)

    def _edit_current(self) -> None:
        key = self.current_key()
        if key and key.kind == LISTENING:
            self.editRequested.emit(key.listening_id)

    def _merge_current(self, direction: str) -> None:
        key = self.current_key()
        if key and key.kind == SESSION:
            option = merge_option(self.store, key.session_id, direction)
            if option.possible:
                self.mergeRequested.emit(option)

    def _delete_current(self) -> None:
        key = self.current_key()
        if key:
            self.deleteRequested.emit(key)

    def actions_for(self, key: NodeKey) -> list[QAction]:
        """Context menu actions of a node (IDEA.md §4.4)."""
        actions = []
        if key.kind == LISTENING:
            for text, signal in ((self.tr("View"), self.viewRequested), (self.tr("Edit"), self.editRequested)):
                act = QAction(text, self)
                act.triggered.connect(lambda _=False, s=signal, i=key.listening_id: s.emit(i))
                actions.append(act)
            actions[-1].setShortcut(QKeySequence(Qt.Key.Key_F2))
        else:
            export = QAction(self.tr("Export…"), self)
            export.triggered.connect(lambda _=False, k=key: self.exportRequested.emit(k))
            actions.append(export)
            if key.kind == SESSION:
                actions += [self.merge_action(merge_option(self.store, key.session_id, d)) for d in (PREVIOUS, NEXT)]
        delete = QAction(self.tr("Delete…"), self)
        delete.setShortcut(QKeySequence(QKeySequence.StandardKey.Delete))
        delete.triggered.connect(lambda _=False, k=key: self.deleteRequested.emit(k))
        actions.append(delete)
        return actions

    def merge_action(self, option: MergeOption) -> QAction:
        """*Merge with previous/next session*: greyed, saying why, when it is not possible."""
        text = (self.tr("Merge with previous session") if option.direction == PREVIOUS
                else self.tr("Merge with next session"))
        if option.gap is not None:
            text += " — " + self.tr("{gap} apart").format(gap=gap_text(option.gap))
        if option.problem == TOO_FAR:
            text += " " + self.tr("(more than 1 h)")
        elif option.problem == OTHER_LOCATION:
            text += " " + self.tr("(another location)")
        act = QAction(text, self)
        act.setShortcut(QKeySequence(MERGE_KEYS[option.direction]))
        act.setEnabled(option.possible)
        act.triggered.connect(lambda _=False, o=option: self.mergeRequested.emit(o))
        return act

    def _context_menu(self, pos) -> None:
        index = self.view.indexAt(pos)
        if not index.isValid():
            return
        self.view.setCurrentIndex(index)
        menu = QMenu(self)
        menu.addActions(self.actions_for(index.data(KEY_ROLE)))
        menu.exec(self.view.viewport().mapToGlobal(pos))
