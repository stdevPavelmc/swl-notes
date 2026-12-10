# SPDX-License-Identifier: GPL-3.0-or-later
"""Application entry point: QApplication setup, translations and main window."""

from __future__ import annotations

import os
import sys
from importlib import resources

from PySide6.QtCore import QLibraryInfo, QLocale, Qt, QTranslator
from PySide6.QtWidgets import QApplication, QLabel, QMainWindow

from swl_notes import __version__

APP_NAME = "SWL Notes"
APP_ID = "swl-notes"
DEFAULT_LANGUAGE = "en"

# Keeps translators alive for the lifetime of the application.
_translators: list[QTranslator] = []


def available_languages() -> list[str]:
    """Languages with a compiled translation shipped in the package, plus English (source)."""
    langs = {DEFAULT_LANGUAGE}
    i18n = resources.files("swl_notes") / "i18n"
    if i18n.is_dir():
        for entry in i18n.iterdir():
            name = entry.name
            if name.startswith(f"{APP_ID}_") and name.endswith(".qm"):
                langs.add(name[len(APP_ID) + 1 : -3])
    return sorted(langs)


def install_translations(app: QApplication, language: str) -> bool:
    """Install the app and Qt translators for ``language``. Returns True if the app one loaded."""
    for translator in _translators:
        app.removeTranslator(translator)
    _translators.clear()
    if language == DEFAULT_LANGUAGE:
        return True

    loaded = False
    qm = resources.files("swl_notes") / "i18n" / f"{APP_ID}_{language}.qm"
    if qm.is_file():
        translator = QTranslator(app)
        if translator.load(str(qm)):
            app.installTranslator(translator)
            _translators.append(translator)
            loaded = True

    qt_translator = QTranslator(app)
    qt_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if qt_translator.load(QLocale(language), "qtbase", "_", qt_dir):
        app.installTranslator(qt_translator)
        _translators.append(qt_translator)
    return loaded


class MainWindow(QMainWindow):
    """Main window. Phase 0: an empty placeholder."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(self.tr("SWL Notes"))
        placeholder = QLabel(self.tr("SWL Notes {version} — under construction").format(version=__version__))
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCentralWidget(placeholder)
        self.resize(1200, 800)


def create_application(argv: list[str]) -> QApplication:
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setStyle("Fusion")
    # Until the settings dialog exists (phase 5), the language can be forced with SWL_NOTES_LANG.
    install_translations(app, os.environ.get("SWL_NOTES_LANG", DEFAULT_LANGUAGE))
    return app


def main(argv: list[str] | None = None) -> int:
    app = create_application(sys.argv if argv is None else argv)
    window = MainWindow()
    window.show()
    return app.exec()
