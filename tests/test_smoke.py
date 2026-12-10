# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 0 smoke tests: version, main window and translation pipeline."""

import re
from pathlib import Path

import pytest

import swl_notes
from swl_notes import app as swl_app

ROOT = Path(__file__).resolve().parents[1]


def test_version_matches_debian_changelog():
    first_line = (ROOT / "debian" / "changelog").read_text(encoding="utf-8").splitlines()[0]
    match = re.match(r"^swl-notes \(([^)]+)\)", first_line)
    assert match, first_line
    assert match.group(1) == swl_notes.__version__


def test_main_window_in_english(qapp):
    swl_app.install_translations(qapp, "en")
    window = swl_app.MainWindow()
    assert window.windowTitle() == "SWL Notes"
    assert "under construction" in window.centralWidget().text()


def test_spanish_translation(qapp):
    if "es" not in swl_app.available_languages():
        pytest.skip("Spanish .qm not compiled (run the build or `make qm`)")
    assert swl_app.install_translations(qapp, "es")
    try:
        window = swl_app.MainWindow()
        assert "en construcción" in window.centralWidget().text()
    finally:
        swl_app.install_translations(qapp, "en")
