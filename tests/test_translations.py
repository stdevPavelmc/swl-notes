# SPDX-License-Identifier: GPL-3.0-or-later
"""Every interface language is complete and safe to format (IDEA.md §4.12)."""

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from swl_notes import app as swl_app
from swl_notes.db.database import DEFAULT_ANTENNAS
from swl_notes.export.human_texts import MONTHS, TEXTS
from swl_notes.ui.spell import SpellChecker

ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = {"ar", "bn", "de", "es", "fr", "hi", "id", "it", "pt", "ru", "ur", "zh"}  # besides English


def messages(language):
    root = ET.parse(ROOT / f"translations/swl-notes_{language}.ts").getroot()
    for context in root.findall("context"):
        for m in context.findall("message"):
            yield context.findtext("name"), m.findtext("source"), m.find("translation")


def test_every_language_has_its_file():
    assert {p.stem.split("_")[1] for p in (ROOT / "translations").glob("*.ts")} == LANGUAGES
    assert set(TEXTS) == set(MONTHS) == set(DEFAULT_ANTENNAS) == LANGUAGES | {"en"}


@pytest.mark.parametrize("language", sorted(LANGUAGES))
def test_translation_is_complete_and_keeps_placeholders(language):
    keys = [(c, s) for c, s, _ in messages(language)]
    assert keys == [(c, s) for c, s, _ in messages("es")]
    for context, source, translation in messages(language):
        text = translation.text or ""
        where = f"{context}: {source!r} → {text!r}"
        assert text.strip() and translation.get("type") is None, where
        for pattern in (r"\{\w*\}", r"<[^>]+>"):
            assert sorted(set(re.findall(pattern, source))) == sorted(set(re.findall(pattern, text))), where
        assert source.count("\n") == text.count("\n"), where


@pytest.mark.parametrize("language", sorted(TEXTS))
def test_human_texts(language):
    texts = TEXTS[language]
    assert len(set(MONTHS[language])) == 12 and set(texts) == set(TEXTS["en"])
    header = texts["header"].format(month=MONTHS[language][11], day=29, year=2026, hhmm="0146")
    assert all(part in header for part in ("29", "2026", "0146", "UTC", MONTHS[language][11]))
    assert "Camagüey" in texts["place"].format(place="Camagüey, Cuba")
    for key in ("radios", "antennas", "both"):
        assert texts[key] in texts["legend"].format(what=texts[key])
    assert "X1" in texts["radio"].format(name="X1") and "X1" in texts["antenna"].format(name="X1")


@pytest.mark.parametrize("language", sorted(LANGUAGES))
def test_window_in_every_language(qapp, tmp_path, language):
    from PySide6.QtCore import QCoreApplication, Qt

    from swl_notes.db import Store, open_database
    from swl_notes.ui.main_window import MainWindow

    if language not in swl_app.available_languages():
        pytest.skip(f"{language} .qm not compiled (run the build or `make qm`)")
    expected = next(t.text for c, s, t in messages(language) if s == "NEW LISTENING")
    try:
        assert swl_app.install_translations(qapp, language)
        window = MainWindow(Store(open_database(tmp_path / "db.sqlite", language)), tmp_path, language)
        window.shutdown()
        assert window.panel.strip.title.text() == expected
        rtl = language in ("ar", "ur")
        assert (window.layoutDirection() == Qt.LayoutDirection.RightToLeft) == rtl
        for widget in (window.panel.sinpo, window.panel.smeter, window.panel.freq, window.panel.dial):
            assert widget.layoutDirection() == Qt.LayoutDirection.LeftToRight
        assert QCoreApplication.translate("QPlatformTheme", "Discard") != "Discard"
        assert QCoreApplication.translate("QWizard", "&Next >") != "&Next >"
    finally:
        swl_app.install_translations(qapp, "en")
    assert qapp.layoutDirection() == Qt.LayoutDirection.LeftToRight


def test_spell_checker_does_not_mark_a_language_it_cannot_check(tmp_path, monkeypatch):
    from swl_notes.ui import spell

    if spell.enchant is None:
        pytest.skip("no enchant")
    monkeypatch.setattr(spell.enchant, "list_languages", lambda: ["en_US", "es_ES"])
    assert spell.default_languages() == ["es_ES", "en_US"]
    assert spell.default_languages("de") == []  # no German dictionary: no checking
    assert spell.default_languages("ru") == ["es_ES", "en_US"]
    monkeypatch.setattr(spell.enchant, "list_languages", lambda: ["de_DE", "en_US", "es_ES", "ru_RU"])
    assert spell.default_languages("de") == ["es_ES", "en_US", "de_DE"]
    monkeypatch.undo()
    assert SpellChecker(tmp_path / "d.txt").check("новости")
