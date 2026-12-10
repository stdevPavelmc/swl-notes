# SPDX-License-Identifier: GPL-3.0-or-later
"""First-run wizard (IDEA.md §4.1 #7): listener → listening profile → radio.

Every page can be left empty; whatever is filled in is saved on *Finish*, and the wizard is not
shown again (everything can be changed later in ⚙).
"""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWizard, QWizardPage

from swl_notes.db import Store
from swl_notes.ui.settings.forms import ListenerForm, LocationForm, RadioForm

FIRST_RUN_SETTING = "first_run_done"


def needs_first_run(store: Store) -> bool:
    if store.get_setting(FIRST_RUN_SETTING):
        return False
    has_items = store.conn.execute(
        "SELECT (SELECT COUNT(*) FROM location) + (SELECT COUNT(*) FROM radio)").fetchone()[0]
    return not has_items


class _FormPage(QWizardPage):
    def __init__(self, title: str, subtitle: str, form, scroll: bool = False) -> None:
        super().__init__()
        self.setTitle(title)
        self.setSubTitle(subtitle)
        self.form = form
        layout = QVBoxLayout(self)
        if scroll:
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setWidget(form)
            layout.addWidget(area)
        else:
            layout.addWidget(form)
            layout.addStretch(1)
        self.error = QLabel()
        self.error.setWordWrap(True)
        layout.addWidget(self.error)

    def is_empty(self) -> bool:
        return not self.form.values().get("name")

    def validatePage(self) -> bool:  # noqa: N802
        if not hasattr(self.form, "problem") or self.is_empty():
            return True
        problem = self.form.problem()
        self.error.setText(f"⚠ {problem}" if problem else "")
        return problem is None


class ListenerPage(_FormPage):
    def is_empty(self) -> bool:
        return False


class FirstRunWizard(QWizard):
    def __init__(self, store: Store, languages: list[str], parent=None) -> None:
        super().__init__(parent)
        self.store = store
        self.setWindowTitle(self.tr("Welcome to SWL Notes"))
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.resize(820, 640)
        self.listener = ListenerForm(languages)
        op = store.get_operator()
        self.listener.load({k: op[k] for k in op.keys()})
        self.location = LocationForm()
        self.radio = RadioForm(compact=True)
        self.addPage(ListenerPage(
            self.tr("About you"),
            self.tr("Your name and callsign appear in exports. All fields are optional."), self.listener))
        self.addPage(_FormPage(
            self.tr("Where you listen from"),
            self.tr("A listening profile is a place you listen from. You can add more later in ⚙."), self.location))
        self.addPage(_FormPage(
            self.tr("Your radio"),
            self.tr("If it has CAT, SWL Notes follows its frequency and mode and shows the S-meter. "
                    "Leave the name empty to skip."), self.radio, scroll=True))
        self.setButtonText(QWizard.WizardButton.FinishButton, self.tr("Start logging"))
        self.finished.connect(self._done)

    def save(self) -> tuple[int | None, int | None]:
        """Write what was filled in; returns (location id, radio id)."""
        values = self.listener.values()
        region = values.pop("itu_region")
        location_id = radio_id = None
        with self.store.transaction():
            self.store.update_operator(**values)
            if region != self.store.itu_region:
                self.store.set_itu_region(region)
            loc = self.location.values()
            if loc["name"]:
                location_id = self.store.save_item("location", None, loc)
                self.store.set_setting("last_location_id", str(location_id))
            radio = self.radio.values()
            if radio["name"]:
                radio_id = self.store.save_item("radio", None, radio)
                self.store.set_setting("last_radio_id", str(radio_id))
            self.store.set_setting(FIRST_RUN_SETTING, "1")
        return location_id, radio_id

    def _done(self, result: int) -> None:
        self.radio.wait_for_test()
        if result == QWizard.DialogCode.Accepted:
            self.save()
        else:
            self.store.set_setting(FIRST_RUN_SETTING, "1")  # not again: everything is in ⚙
