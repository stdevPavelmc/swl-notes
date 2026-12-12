# SPDX-License-Identifier: GPL-3.0-or-later
"""Smoke tests: version, main window and translation pipeline."""

from pathlib import Path

import pytest

from swl_notes import app as swl_app

ROOT = Path(__file__).resolve().parents[1]


def make_window(tmp_path):
    from swl_notes.db import Store, open_database
    from swl_notes.ui.main_window import MainWindow

    window = MainWindow(Store(open_database(tmp_path / "db.sqlite")), tmp_path)
    window.shutdown()  # no timers needed in these checks
    return window


def test_main_window_in_english(qapp, tmp_path):
    swl_app.install_translations(qapp, "en")
    window = make_window(tmp_path)
    assert window.windowTitle() == "SWL Notes"
    assert window.panel.strip.title.text() == "NEW LISTENING"


def test_spanish_translation(qapp, tmp_path):
    if "es" not in swl_app.available_languages():
        pytest.skip("Spanish .qm not compiled (run the build or `make qm`)")
    assert swl_app.install_translations(qapp, "es")
    try:
        window = make_window(tmp_path)
        assert window.panel.strip.title.text() == "NUEVA ESCUCHA"
        assert window.panel.save_button.text() == "Guardar  (Ctrl+Enter)"
    finally:
        swl_app.install_translations(qapp, "en")
