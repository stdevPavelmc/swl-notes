# SPDX-License-Identifier: GPL-3.0-or-later
"""Application entry point: QApplication setup, translations and main window."""

from __future__ import annotations

import argparse
import os
import sys
from importlib import resources
from pathlib import Path

from PySide6.QtCore import QT_TRANSLATE_NOOP, QLibraryInfo, QLocale, QTimer, QTranslator
from PySide6.QtWidgets import QApplication

from swl_notes import __version__
from swl_notes.db import Store, open_database
from swl_notes.domain.sessions import SessionService
from swl_notes.paths import DB_NAME, ensure_data_dir, resolve_data_dir
from swl_notes.system import add_bundled_tools_to_path

APP_NAME = "SWL Notes"
APP_ID = "swl-notes"
DEFAULT_LANGUAGE = "en"

# Qt has no translation of its own for some of our languages (Hindi, Bengali, Indonesian, Urdu): the
# buttons of its standard dialogs come from our files there. Where Qt has one, Qt's wins.
QT_BUTTONS = (
    QT_TRANSLATE_NOOP("QPlatformTheme", "OK"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "Save"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "&Yes"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "&No"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "Close"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "Cancel"),
    QT_TRANSLATE_NOOP("QPlatformTheme", "Discard"),
    QT_TRANSLATE_NOOP("QWizard", "< &Back"),
    QT_TRANSLATE_NOOP("QWizard", "&Next >"),
    QT_TRANSLATE_NOOP("QWizard", "Cancel"),
)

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
    """Install the app and Qt translators for ``language`` and its text direction (right to left in
    Arabic and Urdu). Returns True if the app one loaded."""
    for translator in _translators:
        app.removeTranslator(translator)
    _translators.clear()
    app.setLayoutDirection(QLocale(language).textDirection())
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


def resolve_language(setting: str | None) -> str:
    """Interface language: SWL_NOTES_LANG wins, then ⚙ → Listener ('auto' = the system's, if translated)."""
    available = available_languages()
    forced = os.environ.get("SWL_NOTES_LANG")
    if forced:
        return forced
    if setting == "auto":
        system = QLocale.system().name().split("_")[0]
        return system if system in available else DEFAULT_LANGUAGE
    return setting if setting in available else DEFAULT_LANGUAGE


def current_language() -> str:
    """Language before the database is open (first run): the forced one, else the system's."""
    return resolve_language(os.environ.get("SWL_NOTES_LANG") or "auto")


def create_application(argv: list[str]) -> QApplication:
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setStyle("Fusion")
    app.setWindowIcon(app_icon())
    return app


def app_icon():
    """The installed theme icon; else ``data/swl-notes.svg`` of a source checkout or the Windows build."""
    from PySide6.QtGui import QIcon

    roots = [Path(__file__).resolve().parents[2]]
    if hasattr(sys, "_MEIPASS"):  # PyInstaller build: data files are unpacked there
        roots.insert(0, Path(sys._MEIPASS))
    source = next((r / "data" / "swl-notes.svg" for r in roots if (r / "data" / "swl-notes.svg").is_file()), None)
    return QIcon.fromTheme(APP_ID, QIcon(str(source)) if source else QIcon())


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=APP_ID, description="Shortwave listening logbook.")
    parser.add_argument("--data-dir", help="portable data folder (default: $SWL_NOTES_DIR, else "
                        "~/.local/share/swl-notes or %%LOCALAPPDATA%%\\swl-notes on Windows)")
    parser.add_argument("--self-test", metavar="REPORT", help="check this installation (database, "
                        "translations, audio, hamlib, ffmpeg), write a JSON report and exit")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args, _qt_args = parser.parse_known_args(argv[1:])  # Qt options (-style, …) pass through
    return args


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv if argv is None else argv
    for stream in ("stdout", "stderr"):  # a windowed Windows build has none: printing must not crash
        if getattr(sys, stream) is None:
            setattr(sys, stream, open(os.devnull, "w", encoding="utf-8"))  # noqa: SIM115
    add_bundled_tools_to_path()  # Windows build: its own hamlib and ffmpeg
    args = parse_args(argv)
    app = create_application(argv)
    if args.self_test:
        from swl_notes.selftest import run_self_test

        return run_self_test(Path(args.self_test))
    data_dir = ensure_data_dir(resolve_data_dir(args.data_dir))
    conn = open_database(data_dir / DB_NAME, current_language())
    store = Store(conn)
    language = resolve_language(store.get_operator()["ui_language"])
    install_translations(app, language)
    sessions = SessionService(store)
    app.aboutToQuit.connect(sessions.cleanup_on_exit)
    from swl_notes.ui.main_window import MainWindow  # after QApplication exists

    window = MainWindow(store, data_dir, language, languages=available_languages())
    window.show()
    QTimer.singleShot(0, window.run_first_run_wizard)
    try:
        return app.exec()
    finally:
        conn.close()
