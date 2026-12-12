"""Station Book window (IDEA.md §4.14): add, edit, delete and merge stations' contact data.

Stations alphabetically on the left, actions on top, the fields on the right. Right-click a
station → *Merge / Alias…*: pick the real station; the clicked one is erased and its name joins
the real one's aliases.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from swl_notes.domain.station_book import (
    BookStation,
    StationBook,
    StationBookError,
    join_emails,
    split_aliases,
    split_emails,
)


class MergeDialog(QDialog):
    """Pick the real station that the alias belongs to."""

    def __init__(self, alias: BookStation, stations: list[BookStation], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Merge / Alias"))
        layout = QVBoxLayout(self)
        note = QLabel(self.tr("“{name}” is another name of which station? It is removed from the book and "
                              "added to that station's aliases (with its own aliases and any emails).")
                      .format(name=alias.name))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(self.tr("Filter…"))
        self.filter.setClearButtonEnabled(True)
        layout.addWidget(self.filter)
        self.list = QListWidget()
        for s in stations:
            if s.id != alias.id:
                item = QListWidgetItem(s.name)
                item.setData(Qt.ItemDataRole.UserRole, s.id)
                self.list.addItem(item)
        layout.addWidget(self.list, 1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(self.tr("Merge"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.filter.textChanged.connect(self._filter)
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        self.list.currentItemChanged.connect(self._update_ok)
        self._update_ok()
        self.resize(380, 420)

    def _filter(self, text: str) -> None:
        needle = text.strip().casefold()
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(bool(needle) and needle not in item.text().casefold())

    def _update_ok(self, *_args) -> None:
        item = self.list.currentItem()
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(item is not None and not item.isHidden())

    def chosen_id(self) -> int | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None


class StationBookWindow(QWidget):
    changed = Signal()  # the book changed (the email buttons may now find a station)

    def __init__(self, book: StationBook, parent=None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.book = book
        self.current: BookStation | None = None
        self.dirty = False
        self._loading = False
        self.setWindowTitle(self.tr("Station Book"))

        # Actions on top
        self.add_button = QPushButton(self.tr("＋ Add"))
        self.save_button = QPushButton(self.tr("Save"))
        self.revert_button = QPushButton(self.tr("Revert"))
        self.delete_button = QPushButton(self.tr("Delete"))
        self.merge_button = QPushButton(self.tr("Merge / Alias…"))
        self.from_log_button = QPushButton(self.tr("Add from log"))
        self.from_log_button.setToolTip(self.tr("Add the stations of your listenings that the book does not know "
                                                "yet (by name or alias; “UNID” is skipped)."))
        self.save_button.setShortcut("Ctrl+S")
        self.search = QLineEdit()
        self.search.setPlaceholderText(self.tr("Search name, alias, email…"))
        self.search.setClearButtonEnabled(True)
        top = QHBoxLayout()
        for b in (self.add_button, self.save_button, self.revert_button, self.delete_button, self.merge_button,
                  self.from_log_button):
            top.addWidget(b)
        top.addStretch(1)
        top.addWidget(self.search)

        # Stations on the left
        self.list = QListWidget()
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.count_label = QLabel()
        self.count_label.setEnabled(False)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(self.list, 1)
        left_layout.addWidget(self.count_label)

        # Fields on the right
        self.name = QLineEdit()
        self.person = QLineEdit()
        self.person.setPlaceholderText(self.tr("QSL manager, frequency manager…"))
        self.emails = QLineEdit()
        self.emails.setPlaceholderText("qsl@station.org, info@station.org")
        self.address1 = QLineEdit()
        self.address2 = QLineEdit()
        self.address1.setPlaceholderText(self.tr("Street, P.O. Box…"))
        self.address2.setPlaceholderText(self.tr("City, postal code, country"))
        self.notes = QPlainTextEdit()
        self.aliases = QPlainTextEdit()
        self.aliases.setPlaceholderText(self.tr("One per line: short forms and typos (R. Romania Int., RRI…)"))
        self.aliases.setToolTip(self.tr("A listening whose station is any of these names finds this station "
                                        "(case, “?” and “{maybe}” do not matter)."))
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        form_widget = QWidget()
        form = QFormLayout(form_widget)
        form.addRow(self.tr("Station"), self.name)
        form.addRow(self.tr("Contact person"), self.person)
        form.addRow(self.tr("Email"), self.emails)
        form.addRow(self.tr("Address"), self.address1)
        form.addRow("", self.address2)
        form.addRow(self.tr("Notes"), self.notes)
        form.addRow(self.tr("Aliases"), self.aliases)
        form.addRow("", self.hint)
        self.form_widget = form_widget

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(form_widget)
        split.setStretchFactor(1, 1)
        split.setSizes([260, 520])
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(split, 1)

        self.add_button.clicked.connect(self.add_station)
        self.save_button.clicked.connect(self.save_current)
        self.revert_button.clicked.connect(self.revert)
        self.delete_button.clicked.connect(self.delete_current)
        self.merge_button.clicked.connect(lambda: self.merge(self.current))
        self.from_log_button.clicked.connect(self.add_from_log)
        self.search.textChanged.connect(self._filter)
        self.list.currentItemChanged.connect(self._selection_changed)
        self.list.customContextMenuRequested.connect(self._menu)
        for w in (self.name, self.person, self.emails, self.address1, self.address2):
            w.textChanged.connect(self._edited)
        for w in (self.notes, self.aliases):
            w.textChanged.connect(self._edited)
        self.resize(820, 560)
        self.reload()

    # -- list -------------------------------------------------------------------------------------
    def reload(self, select_id: int | None = None) -> None:
        if select_id is None and self.current is not None:
            select_id = self.current.id
        self.stations = self.book.stations()
        self.list.blockSignals(True)
        self.list.clear()
        for s in self.stations:
            item = QListWidgetItem(s.name + ("" if s.emails else "  ·"))
            item.setData(Qt.ItemDataRole.UserRole, s.id)
            item.setToolTip(join_emails(s.emails) or self.tr("no email yet"))
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._filter(self.search.text())
        self.count_label.setText(self.tr("{n} stations · {m} with email").format(
            n=len(self.stations), m=sum(1 for s in self.stations if s.emails)))
        row = next((i for i, s in enumerate(self.stations) if s.id == select_id), 0 if self.stations else -1)
        self.list.setCurrentRow(row)
        if row < 0:
            self.show_station(None)

    def _filter(self, text: str) -> None:
        needle = text.strip().casefold()
        for i in range(self.list.count()):
            s = self.stations[i]
            hay = " ".join([s.name, s.person, *s.emails, *s.aliases]).casefold()
            self.list.item(i).setHidden(bool(needle) and needle not in hay)

    def item_for(self, station_id: int) -> QListWidgetItem | None:
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) == station_id:
                return self.list.item(i)
        return None

    def _selection_changed(self, current, previous) -> None:
        if self._loading:
            return
        target_id = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        if self.dirty:
            previous_id = previous.data(Qt.ItemDataRole.UserRole) if previous is not None else None
            if not self.confirm_leave():  # stay on the station being edited
                self._select_quietly(previous_id)
                return
            self._select_quietly(target_id)  # saving reloaded the list
        self.show_station(self.book.get(target_id) if target_id is not None else None)

    def _select_quietly(self, station_id: int | None) -> None:
        self.list.blockSignals(True)
        item = self.item_for(station_id) if station_id is not None else None
        if item is None:
            self.list.setCurrentRow(-1)
        else:
            self.list.setCurrentItem(item)
        self.list.blockSignals(False)

    # -- fields -----------------------------------------------------------------------------------
    def show_station(self, station: BookStation | None) -> None:
        self._loading = True
        try:
            self.current = station
            s = station or BookStation()
            self.name.setText(s.name)
            self.person.setText(s.person)
            self.emails.setText(join_emails(s.emails))
            self.address1.setText(s.address1)
            self.address2.setText(s.address2)
            self.notes.setPlainText(s.notes)
            self.aliases.setPlainText("\n".join(s.aliases))
            self.hint.clear()
        finally:
            self._loading = False
        self.dirty = False
        self.form_widget.setEnabled(station is not None)
        self._update_buttons()

    def edited_station(self) -> BookStation:
        base = self.current or BookStation()
        return BookStation(base.id, self.name.text().strip(), self.person.text().strip(),
                           split_emails(self.emails.text()), self.address1.text().strip(),
                           self.address2.text().strip(), self.notes.toPlainText().rstrip(),
                           split_aliases(self.aliases.toPlainText()))

    def _edited(self) -> None:
        if not self._loading:
            self.dirty = True
            bad = self.edited_station().bad_emails()
            self.hint.setText(self.tr("⚠ Not an email address: {list}").format(list=", ".join(bad)) if bad else "")
            self._update_buttons()

    def _update_buttons(self) -> None:
        has = self.current is not None
        self.save_button.setEnabled(has and self.dirty)
        self.revert_button.setEnabled(has and self.dirty)
        self.delete_button.setEnabled(has and self.current.id is not None)
        self.merge_button.setEnabled(has and self.current.id is not None and len(self.stations) > 1)

    # -- actions ----------------------------------------------------------------------------------
    def add_station(self) -> None:
        if self.dirty and not self.confirm_leave():
            return
        self.list.blockSignals(True)
        self.list.setCurrentRow(-1)
        self.list.blockSignals(False)
        self.show_station(BookStation())
        self.form_widget.setEnabled(True)
        self.dirty = True
        self._update_buttons()
        self.name.setFocus()

    def save_current(self) -> bool:
        if self.current is None:
            return True
        station = self.edited_station()
        try:
            station_id = self.book.save(station)
        except StationBookError as exc:
            self.hint.setText("⚠ " + self._error_text(exc, station.name))
            return False
        self.dirty = False
        self.current = station
        self.reload(station_id)
        self.changed.emit()
        return True

    def _error_text(self, exc: StationBookError, name: str) -> str:
        if not name:
            return self.tr("The station needs a name.")
        if "already" in str(exc):
            return self.tr("“{name}” is already in the book: merge them instead.").format(name=name)
        return str(exc)

    def revert(self) -> None:
        self.dirty = False
        current = self.book.get(self.current.id) if self.current and self.current.id else None
        if current is None:
            self.reload()
        else:
            self.show_station(current)

    def delete_current(self) -> None:
        if self.current is None or self.current.id is None:
            return
        if not self.ask(self.tr("Delete “{name}” from the Station Book? Its listenings are not touched.")
                        .format(name=self.current.name), self.tr("Delete")):
            return
        self.book.delete(self.current.id)
        self.current, self.dirty = None, False
        self.reload()
        self.changed.emit()

    def add_from_log(self) -> int:
        if self.dirty and not self.confirm_leave():
            return 0
        names = sorted({lst.station for lst in self.book.store.listenings()
                        if lst.station.strip() and lst.station.strip().upper() != "UNID"}, key=str.casefold)
        added = self.book.add_names(names)
        self.reload()
        self.hint.setText(self.tr("{n} stations added from the log.").format(n=added))
        if added:
            self.changed.emit()
        return added

    def _menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        if item is None:
            return
        station = self.book.get(item.data(Qt.ItemDataRole.UserRole))
        menu = QMenu(self)
        merge = menu.addAction(self.tr("Merge / Alias…"))
        merge.setEnabled(len(self.stations) > 1)
        merge.triggered.connect(lambda: self.merge(station))
        delete = menu.addAction(self.tr("Delete"))
        delete.triggered.connect(lambda: (self.list.setCurrentItem(item), self.delete_current()))
        self.open_menu(menu, self.list.viewport().mapToGlobal(pos))

    def open_menu(self, menu: QMenu, at) -> None:
        menu.exec(at)

    def merge(self, station: BookStation | None) -> None:
        if station is None or station.id is None:
            return
        if self.dirty and not self.confirm_leave():
            return
        dialog = MergeDialog(station, self.book.stations(), self)
        if not self.run_dialog(dialog):
            return
        into_id = dialog.chosen_id()
        if into_id is None:
            return
        self.book.merge(station.id, into_id)
        self.current, self.dirty = None, False
        self.reload(into_id)
        self.changed.emit()

    # -- asking (patched in tests) ------------------------------------------------------------------
    def run_dialog(self, dialog: QDialog) -> bool:
        return dialog.exec() == QDialog.DialogCode.Accepted

    def ask(self, text: str, yes: str) -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, self.tr("Station Book"), text, parent=self)
        ok = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is ok

    def confirm_leave(self) -> bool:
        """Unsaved changes: save them, or stay."""
        box = QMessageBox(QMessageBox.Icon.Question, self.tr("Station Book"),
                          self.tr("Save the changes to “{name}”?").format(name=self.name.text() or "—"), parent=self)
        save = box.addButton(self.tr("Save"), QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton(self.tr("Discard"), QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is save:
            return self.save_current()
        if box.clickedButton() is discard:
            self.dirty = False
            return True
        return False

    def closeEvent(self, event) -> None:  # noqa: N802
        if self.dirty and not self.confirm_leave():
            event.ignore()
            return
        super().closeEvent(event)
