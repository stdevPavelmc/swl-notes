# SPDX-License-Identifier: GPL-3.0-or-later
"""Light / dark / follow-the-system theme (IDEA.md §4.11) and colours of our own widgets."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

THEME_SYSTEM = "system"
THEME_LIGHT = "light"
THEME_DARK = "dark"
THEMES = (THEME_SYSTEM, THEME_LIGHT, THEME_DARK)

_SCHEMES = {
    THEME_SYSTEM: Qt.ColorScheme.Unknown,  # Unknown = follow the desktop
    THEME_LIGHT: Qt.ColorScheme.Light,
    THEME_DARK: Qt.ColorScheme.Dark,
}


def _palette(dark: bool) -> QPalette:
    """Explicit Fusion palettes, so light/dark work on every desktop (not all honour colorScheme)."""
    if not dark:
        return QApplication.style().standardPalette()
    p = QPalette()
    role, group = QPalette.ColorRole, QPalette.ColorGroup
    colors = {
        role.Window: "#2b2d30", role.WindowText: "#e6e6e6", role.Base: "#1e1f22",
        role.AlternateBase: "#2b2d30", role.ToolTipBase: "#3c3f41", role.ToolTipText: "#e6e6e6",
        role.PlaceholderText: "#8c8f94", role.Text: "#e6e6e6", role.Button: "#3c3f41",
        role.ButtonText: "#e6e6e6", role.BrightText: "#ff6b6b", role.Link: "#6cb4ff",
        role.Highlight: "#2f65ca", role.HighlightedText: "#ffffff", role.Light: "#4a4d50",
        role.Midlight: "#3f4245", role.Mid: "#33363a", role.Dark: "#1a1b1e", role.Shadow: "#000000",
    }
    for r, c in colors.items():
        p.setColor(r, QColor(c))
    for r in (role.WindowText, role.Text, role.ButtonText):
        p.setColor(group.Disabled, r, QColor("#7a7d82"))
    return p


_current = THEME_SYSTEM


class _Notifier(QObject):
    changed = Signal(str)


notifier = _Notifier()  # emits after apply_theme(); desktop changes arrive as palette events


def apply_theme(theme: str) -> None:
    """Apply instantly. With ``system`` the platform palette is used and followed while running."""
    global _current
    _current = theme if theme in THEMES else THEME_SYSTEM
    QGuiApplication.styleHints().setColorScheme(_SCHEMES[_current])
    app = QApplication.instance()
    if app is None:
        return
    if _current == THEME_SYSTEM:
        app.setPalette(QPalette())  # back to the platform palette
    else:
        app.setPalette(_palette(_current == THEME_DARK))
    notifier.changed.emit(_current)


def current_theme() -> str:
    return _current


def is_dark() -> bool:
    app = QApplication.instance()
    if app is not None:
        return app.palette().color(QPalette.ColorRole.Window).lightness() < 128
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


@dataclass(frozen=True)
class StripColors:
    background: str
    border: str
    text: str


# Mode strip colours (text on background ≥ 4.5:1, WCAG AA).
_STRIPS = {
    False: {
        "new": StripColors("#e6f4ea", "#34a853", "#0d5223"),
        "viewing": StripColors("#eceff1", "#90a4ae", "#263238"),
        "editing": StripColors("#fff4e0", "#f29900", "#6b3d00"),
        "closing": StripColors("#fff4e0", "#f29900", "#6b3d00"),
    },
    True: {
        "new": StripColors("#16301f", "#34a853", "#a8e6b8"),
        "viewing": StripColors("#263238", "#78909c", "#e0e6ea"),
        "editing": StripColors("#3a2a0c", "#f29900", "#ffd699"),
        "closing": StripColors("#3a2a0c", "#f29900", "#ffd699"),
    },
}


def strip_colors(mode: str) -> StripColors:
    return _STRIPS[is_dark()][mode]


def misspelling_color() -> str:
    return "#ff6b6b" if is_dark() else "#d93025"


def suggestion_color() -> str:
    """Grey for automatic values (station, SINPO S) until the user confirms them."""
    return "#9aa0a6" if is_dark() else "#80868b"
