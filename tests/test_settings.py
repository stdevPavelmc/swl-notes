# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 5: settings dialog, first-run wizard, interface language and CAT in the main window."""

import os
import shutil
import time
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QCoreApplication, QLocale
from PySide6.QtWidgets import QApplication, QMessageBox

from swl_notes.db import Store, open_database
from swl_notes.domain.bands import REGION_2
from swl_notes.domain.sessions import Equipment, SessionService
from swl_notes.ui import theme
from swl_notes.ui.fields import default_languages
from swl_notes.ui.listening_panel import EDITING, NEW, VIEWING
from swl_notes.ui.settings.dialog import SettingsDialog, suggested_languages
from swl_notes.ui.settings.forms import LocationForm, RadioForm, suggest_poll_ms
from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING, FirstRunWizard, needs_first_run

# every rigctld test here talks to the simulated FT-991A, a Unix pseudo-terminal (Windows: com0com,
# docs/windows-roadmap.md)
needs_rigctld = pytest.mark.skipif(shutil.which("rigctld") is None or not hasattr(os, "openpty"),
                                   reason="needs rigctld and a Unix pseudo-terminal (simulated FT-991A)")


@pytest.fixture
def store(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    yield Store(conn)
    conn.close()


@pytest.fixture
def dialog(qapp, store, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.StandardButton.Ok)
    store.save_item("radio", None, {"name": "Yaesu FT-991A", "has_cat": 1, "hamlib_model": 1035,
                                    "serial_port": "/dev/ft991a", "baud": 38400})
    store.save_item("radio", None, {"name": "TECSUN PL-880"})
    store.save_item("location", None, {"name": "Home"})
    d = SettingsDialog(store, tmp_path, ["en", "es"], default_languages())
    yield d
    d.reject()


# -- forms ----------------------------------------------------------------------------
def test_grid_locator_validation(qapp):
    form = LocationForm()
    form.name.setText("Home")
    for grid, ok in (("EL83", True), ("el83ra", True), ("EL8", False), ("ZZ99", False)):
        form.grid.setText(grid)
        assert (form.problem() is None) == ok, grid
    form.grid.setText("el83RA")
    assert form.values()["grid_locator"] == "EL83ra"
    form.name.clear()
    form.grid.clear()
    assert form.problem()


def test_radio_form_round_trip_and_rules(qapp):
    form = RadioForm()
    values = {"name": "Yaesu FT-991A", "has_cat": 1, "cat_backend": "managed", "hamlib_model": 1035,
              "serial_port": "/dev/ft991a", "baud": 38400, "stop_bits": 2, "handshake": "Hardware",
              "poll_freq_ms": 500}
    form.load(values)
    got = form.values()
    assert {k: got[k] for k in values} == values
    assert got["parity"] is None and got["data_bits"] is None  # "(default)": leave it to hamlib
    assert form.problem() is None
    form.port.setEditText("")
    assert "serial port" in form.problem()
    form.external.setChecked(True)
    assert form.problem() is None and not form.managed_box.isEnabled() and not form.retry.isEnabled()
    form.has_cat.setChecked(False)
    assert not form.cat_box.isEnabled()
    form.model.setEditText("1")
    assert form.values()["hamlib_model"] == 1


@pytest.mark.parametrize("latency, poll", [(4, 250), (25, 250), (40, 400), (80, 750), (200, 1800)])
def test_suggested_poll_interval(latency, poll):
    assert suggest_poll_ms(latency) == poll


@needs_rigctld
def test_connection_test_with_simulated_ft991a(qapp):
    from fake_ft991 import FakeFT991

    form = RadioForm()
    with FakeFT991() as rig:
        form.load({"name": "FT-991A", "has_cat": 1, "hamlib_model": 1035, "serial_port": rig.port,
                   "baud": 38400, "timeout_ms": 1000, "retry": 1, "poll_freq_ms": 100})
        form.run_test()
        form.wait_for_test()
        QCoreApplication.processEvents()
        assert form.last_test, form.test_result.text()
        assert form.last_test["freq_hz"] == 11_930_000 and form.last_test["mode"] == "AM"
        assert "11930" in form.test_result.text().replace(" ", "").replace(".", "")
        form.apply_suggestion()
        assert form.poll_freq.value() == form.last_test["suggested_ms"] >= 250
        assert rig.tx_attempts == []


# -- dialog ---------------------------------------------------------------------------
def test_dialog_saves_only_on_save(dialog, store):
    dialog.tabs.setCurrentIndex(dialog.TAB_RADIOS)
    dialog.radios.list.setCurrentRow(0)  # TECSUN PL-880 (sorted by name)
    dialog.radio_form.name.setText("PL-880 portable")
    dialog.antennas.add()
    dialog.antennas.form.name.setText("Loop")
    assert sorted(r["name"] for r in store.list_items("radio")) == ["TECSUN PL-880", "Yaesu FT-991A"]
    dialog.save()
    assert sorted(r["name"] for r in store.list_items("radio")) == ["PL-880 portable", "Yaesu FT-991A"]
    assert "Loop" in [r["name"] for r in store.list_items("antenna")]
    # Untouched records are not rewritten.
    assert store.get_item("radio", 1)["hamlib_model"] == 1035


def test_dialog_cancel_discards_and_restores_theme(dialog, store):
    before = store.get_setting("theme")
    dialog.locations.add()
    dialog.locations.form.name.setText("Beach")
    dialog.general.theme.setCurrentIndex(dialog.general.theme.findData(theme.THEME_DARK))
    assert theme.current_theme() == theme.THEME_DARK  # live preview
    dialog.reject()
    assert theme.current_theme() == before
    assert [r["name"] for r in store.list_items("location")] == ["Home"]


def test_dialog_refuses_invalid_record(dialog, store):
    dialog.locations.add()
    dialog.locations.form.name.setText("Beach")
    dialog.locations.form.grid.setText("EL8")
    dialog.save()
    assert dialog.result() == 0 and dialog.tabs.currentIndex() == dialog.TAB_LOCATIONS
    assert [r["name"] for r in store.list_items("location")] == ["Home"]


def test_archive_and_duplicate(dialog, store):
    dialog.radios.list.setCurrentRow(1)  # Yaesu
    dialog.radios.duplicate()
    assert dialog.radio_form.values()["name"].endswith("(copy)")
    assert dialog.radio_form.values()["hamlib_model"] == 1035
    dialog.radios.list.setCurrentRow(0)
    dialog.radios.toggle_archived()
    dialog.save()
    assert sorted(r["name"] for r in store.list_items("radio")) == ["Yaesu FT-991A", "Yaesu FT-991A (copy)"]
    archived = [r["name"] for r in store.list_items("radio", include_archived=True) if r["archived"]]
    assert archived == ["TECSUN PL-880"]


def test_listener_region_and_language(dialog, store):
    sid = SessionService(store).save_new_listening(7_250_000, Equipment(None, None, None, None),
                                                   datetime(2026, 2, 1, 21, 0, tzinfo=UTC)).session_id
    assert sid
    assert store.listenings()[0].band == "41m"  # extended
    dialog.listener.first_name.setText("Pavel")
    dialog.listener.callsign.setText("co7wt")
    dialog.listener.callsign.textEdited.emit("co7wt")
    dialog.listener.region.setCurrentIndex(dialog.listener.region.findData(REGION_2))
    dialog.listener.language.setCurrentIndex(dialog.listener.language.findData("es"))
    results = []
    dialog.applied.connect(results.append)
    dialog.save()
    op = store.get_operator()
    assert (op["first_name"], op["callsign"], op["ui_language"], op["itu_region"]) == ("Pavel", "CO7WT", "es", "2")
    assert results[0].region_changed and results[0].bands_recalculated == 1 and results[0].language_changed
    assert store.listenings()[0].band == "40m-ham"


def test_listener_qsl_address(dialog, store):
    box = dialog.listener.qsl_address
    assert dialog.listener.layout().labelForField(box).text() == "Physical QSL Address"
    assert box.height() >= box.fontMetrics().lineSpacing() * 4  # four lines in view
    box.setPlainText("Pavel Milanes\n\n  Calle 1 #23  \nCamagüey 70100\nCuba\nextra line")
    dialog.save()
    assert store.get_operator()["qsl_address"] == "Pavel Milanes\nCalle 1 #23\nCamagüey 70100\nCuba"  # 4 lines kept
    dialog.load()
    assert box.toPlainText() == "Pavel Milanes\nCalle 1 #23\nCamagüey 70100\nCuba"


def test_general_settings_and_languages(dialog, store):
    g = dialog.general
    g.tolerance.setValue(8)
    g.gap.setValue(45)
    g.languages.setPlainText("Esperanto\nSpanish\n\nEsperanto")
    dialog.audio.max_duration.setTime(dialog.audio.max_duration.time().fromMSecsSinceStartOfDay(90_000))
    dialog.save()
    assert store.get_int_setting("station_tolerance_khz", 0) == 8
    assert store.get_int_setting("session_gap_minutes", 0) == 45
    assert store.get_int_setting("rec_max_seconds", 0) == 90
    assert suggested_languages(store, ("X",)) == ("Esperanto", "Spanish")
    store.set_setting("suggested_languages", "")
    assert suggested_languages(store, ("X",)) == ("X",)


# -- first run ------------------------------------------------------------------------
def test_first_run_wizard(qapp, store):
    assert needs_first_run(store)
    wizard = FirstRunWizard(store, ["en", "es"])
    wizard.listener.first_name.setText("Pavel")
    wizard.location.name.setText("Home — Havana")
    wizard.location.grid.setText("EL83")
    wizard.radio.name.setText("TECSUN PL-880")
    location_id, radio_id = wizard.save()
    assert store.get_operator()["first_name"] == "Pavel"
    assert store.get_item("location", location_id)["grid_locator"] == "EL83"
    assert not store.get_item("radio", radio_id)["has_cat"]
    assert store.get_setting("last_radio_id") == str(radio_id)
    assert not needs_first_run(store)


def test_first_run_skipped_when_cancelled_or_configured(qapp, store):
    wizard = FirstRunWizard(store, ["en"])
    wizard._done(0)  # Cancel
    assert store.get_setting(FIRST_RUN_SETTING) == "1" and not needs_first_run(store)
    store.set_setting(FIRST_RUN_SETTING, "")
    store.add_radio("Existing")
    assert not needs_first_run(store)  # databases from before phase 5 are not asked again


def test_resolve_language(monkeypatch):
    from swl_notes import app

    monkeypatch.delenv("SWL_NOTES_LANG", raising=False)
    monkeypatch.setattr(app, "available_languages", lambda: ["en", "es"])
    assert app.resolve_language("es") == "es"
    assert app.resolve_language("fr") == "en"
    assert app.resolve_language(None) == "en"
    for system, expected in (("es_CU", "es"), ("sv_SE", "en"), ("C", "en")):  # no translation: English
        monkeypatch.setattr(app, "QLocale", SimpleNamespace(system=lambda name=system: QLocale(name)))
        assert app.resolve_language("auto") == app.current_language() == expected
    monkeypatch.setenv("SWL_NOTES_LANG", "es")
    assert app.resolve_language("en") == "es"


# -- main window with CAT -------------------------------------------------------------
def wait_until(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def cat_window(qapp, tmp_path, monkeypatch):
    from fake_ft991 import FakeFT991

    from swl_notes.ui.main_window import MainWindow

    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Cancel)
    conn = open_database(tmp_path / "db.sqlite")
    store = Store(conn)
    rig = FakeFT991().start()
    radio = store.save_item("radio", None, {
        "name": "Yaesu FT-991A", "has_cat": 1, "hamlib_model": 1035, "serial_port": rig.port, "baud": 38400,
        "timeout_ms": 1000, "retry": 1, "poll_freq_ms": 100, "poll_level_ms": 100, "debounce_ms": 50})
    manual = store.save_item("radio", None, {"name": "TECSUN PL-880"})
    store.set_setting("last_radio_id", str(radio))
    store.set_setting(FIRST_RUN_SETTING, "1")
    window = MainWindow(store, tmp_path, "en")
    window.manual_radio = manual
    yield window, store, rig
    window.panel.dirty = False
    window.close()
    window.shutdown()
    window.deleteLater()
    QApplication.processEvents()
    rig.stop()
    conn.close()
    assert rig.tx_attempts == []


@needs_rigctld
def test_window_follows_radio_and_radio_follows_window(cat_window):
    window, store, rig = cat_window
    panel = window.panel
    assert wait_until(lambda: window.cat.connected), window.cat.detail
    assert wait_until(lambda: panel.freq.frequency_hz() == 11_930_000)
    assert panel.modulation.value() == "AM" and not panel.dirty
    assert "CAT" in window.cat_status.text() and "connected" in panel.cat.toolTip()
    assert wait_until(lambda: panel.smeter.available and panel.smeter.levels() is not None)

    rig.freq_a = 9_650_000
    rig.mode = "2"
    assert wait_until(lambda: panel.freq.frequency_hz() == 9_650_000 and panel.modulation.value() == "USB")
    assert panel.band_label.text() == "31m"

    panel.freq.step(6, 1)  # user: +1 kHz on the display
    assert wait_until(lambda: rig.freq_a == 9_651_000)
    panel.modulation.set_value("AM")
    panel.modeChosen.emit("AM")
    assert wait_until(lambda: rig.mode_name == "AM")


@needs_rigctld
def test_loading_a_listening_tunes_the_radio_and_editing_is_decoupled(cat_window):
    window, store, rig = cat_window
    panel = window.panel
    assert wait_until(lambda: window.cat.connected), window.cat.detail
    lid = SessionService(store).save_new_listening(
        5_025_000, Equipment(None, None, None, None), datetime(2026, 2, 1, 21, 0, tzinfo=UTC),
        station="Radio Rebelde", mode="LSB").listening_id
    window.reload_tree()
    window.view_listening(lid)
    assert wait_until(lambda: rig.freq_a == 5_025_000 and rig.mode_name == "LSB")
    window.edit_listening(lid)
    assert panel.mode == EDITING
    rig.freq_a = 6_000_000
    time.sleep(0.4)
    QCoreApplication.processEvents()
    assert panel.freq.frequency_hz() == 5_025_000  # the old listening is not changed by the dial
    window.discard()
    assert panel.mode in (NEW, VIEWING)


@needs_rigctld
def test_switching_to_a_radio_without_cat_stops_the_link(cat_window):
    window, store, rig = cat_window
    assert wait_until(lambda: window.cat.connected), window.cat.detail
    store.set_setting("last_radio_id", str(window.manual_radio))
    window.update_cat()
    assert wait_until(lambda: window.cat.state == "off")
    assert not window.panel.cat.isEnabled() and not window.panel.smeter.isEnabled()
    assert window.cat_status.text() == ""
