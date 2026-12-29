# SPDX-License-Identifier: GPL-3.0-or-later
"""Comments editor with Spanish + English spell checking at the same time (IDEA.md §4.8), plus
the interface language when its dictionary is installed.

A word is correct if any dictionary knows it, or it is in the personal word list, which is
kept in the portable data folder (``dictionary.txt``) so it travels with the log.
Words with digits and all-caps abbreviations (UNID, SINPO, QSB) are never flagged.
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import QLocale, QRegularExpression, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPlainTextEdit

from swl_notes.ui import theme

try:
    import enchant
except ImportError:  # spell checking is optional
    enchant = None

WORD_RE = QRegularExpression(r"\b[\p{L}][\p{L}'’]*\b")


OTHER_SCRIPTS = ("ar", "bn", "hi", "ru", "ur", "zh")  # interface languages not in the Latin alphabet


def _pick(prefix: str, preferred: list[str]) -> str | None:
    available = enchant.list_languages() if enchant else []
    for tag in preferred:
        if tag in available:
            return tag
    for tag in sorted(available):
        if tag == prefix or tag.startswith(prefix + "_"):
            return tag
    return None


def default_languages(ui_language: str = "en") -> list[str]:
    """Spanish (the system's variant if it is Spanish, else es_ES), English (en_US) and the interface
    language. Empty (no checking) if that one uses the Latin alphabet and has no dictionary: every
    word of a comment written in it would be marked."""
    # Qt names the locale es_ES on every system (Windows' own name would be Spanish_Spain)
    system = QLocale.system().name()
    es = _pick("es", ([system] if system.startswith("es_") else []) + ["es_ES"])
    en = _pick("en", ([system] if system.startswith("en_") else []) + ["en_US"])
    if ui_language in ("es", "en"):
        return [tag for tag in (es, en) if tag]
    own = _pick(ui_language, [system] if system.startswith(ui_language) else [])
    if own is None and ui_language not in OTHER_SCRIPTS:
        return []
    return [tag for tag in (es, en, own) if tag]


class SpellChecker:
    def __init__(self, personal_path: Path | None = None, languages: list[str] | None = None,
                 ui_language: str = "en") -> None:
        self.languages = languages if languages is not None else default_languages(ui_language)
        self.latin_only = not any(tag.split("_")[0] in OTHER_SCRIPTS for tag in self.languages)
        self.dicts = [enchant.Dict(tag) for tag in self.languages] if enchant else []
        self.personal_path = personal_path
        self.personal: set[str] = set()
        if personal_path and personal_path.is_file():
            self.personal = {w.strip() for w in personal_path.read_text(encoding="utf-8").splitlines() if w.strip()}

    @property
    def available(self) -> bool:
        return bool(self.dicts)

    @staticmethod
    def ignorable(word: str) -> bool:
        return len(word) < 2 or word.isupper() or any(c.isdigit() for c in word)

    def check(self, word: str) -> bool:
        word = word.replace("’", "'")
        if self.ignorable(word) or word in self.personal or word.lower() in self.personal:
            return True
        if self.latin_only and any(c.isalpha() and c > "\u024f" for c in word):
            return True  # Cyrillic, Arabic, Chinese…: no dictionary to check it with
        return not self.dicts or any(d.check(word) for d in self.dicts)

    def suggest(self, word: str, limit: int = 8) -> list[str]:
        seen: list[str] = []
        for d in self.dicts:
            for s in d.suggest(word):
                if s not in seen:
                    seen.append(s)
        return seen[:limit]

    def add(self, word: str) -> None:
        self.personal.add(word)
        if self.personal_path:
            self.personal_path.parent.mkdir(parents=True, exist_ok=True)
            self.personal_path.write_text("\n".join(sorted(self.personal)) + "\n", encoding="utf-8")


class SpellHighlighter(QSyntaxHighlighter):
    def __init__(self, document, checker: SpellChecker) -> None:
        super().__init__(document)
        self.checker = checker

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        if not self.checker.available:
            return
        fmt = QTextCharFormat()
        fmt.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SpellCheckUnderline)
        fmt.setUnderlineColor(QColor(theme.misspelling_color()))
        it = WORD_RE.globalMatch(text)
        while it.hasNext():
            m = it.next()
            if not self.checker.check(m.captured(0)):
                self.setFormat(m.capturedStart(0), m.capturedLength(0), fmt)


class SpellTextEdit(QPlainTextEdit):
    """Plain-text comments editor. Enter = new line; Ctrl+Enter emits ``submitted``."""

    submitted = Signal()
    imageReceived = Signal(object)  # QMimeData with an image pasted or dropped here

    def __init__(self, checker: SpellChecker, parent=None) -> None:
        super().__init__(parent)
        self.checker = checker
        self.highlighter = SpellHighlighter(self.document(), checker)
        self.setTabChangesFocus(True)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()  # half of Qt's default height: room for the band dial (IDEA.md §4.3)
        return QSize(hint.width(), max(hint.height() // 2, self.fontMetrics().lineSpacing() * 3 + 12))

    def _is_submit(self, event) -> bool:
        return event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and bool(
            event.modifiers() & Qt.KeyboardModifier.ControlModifier
        )

    def keyPressEvent(self, event) -> None:  # noqa: N802
        # Normally the window's Ctrl+Enter shortcut handles this; this is the fallback.
        if self._is_submit(event):
            self.submitted.emit()
            return
        super().keyPressEvent(event)

    # Images pasted (Ctrl+V) or dropped on the comments become attachments, not text.
    @staticmethod
    def _image_mime(source) -> bool:
        from swl_notes.ui.widgets.attachments import has_image

        return has_image(source)

    def canInsertFromMimeData(self, source) -> bool:  # noqa: N802
        return self._image_mime(source) or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if self._image_mime(source):
            self.imageReceived.emit(source)
            return
        super().insertFromMimeData(source)

    def misspelled_words(self) -> list[str]:
        found = []
        it = WORD_RE.globalMatch(self.toPlainText())
        while it.hasNext():
            word = it.next().captured(0)
            if not self.checker.check(word):
                found.append(word)
        return found

    def word_at(self, cursor: QTextCursor) -> tuple[QTextCursor, str]:
        cursor.select(QTextCursor.SelectionType.WordUnderCursor)
        return cursor, cursor.selectedText()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = self.createStandardContextMenu()
        cursor, word = self.word_at(self.cursorForPosition(event.pos()))
        if word and re.match(r"^\w", word) and not self.checker.check(word):
            first = menu.actions()[0] if menu.actions() else None
            suggestions = self.checker.suggest(word)
            for s in suggestions:
                act = QAction(s, menu)
                act.triggered.connect(lambda _=False, s=s, c=QTextCursor(cursor): self._replace(c, s))
                menu.insertAction(first, act)
            if not suggestions:
                none = QAction(self.tr("(no suggestions)"), menu)
                none.setEnabled(False)
                menu.insertAction(first, none)
            add = QAction(self.tr("Add “{word}” to dictionary").format(word=word), menu)
            add.triggered.connect(lambda _=False, w=word: self._add_word(w))
            menu.insertAction(first, add)
            menu.insertSeparator(first)
        menu.exec(event.globalPos())

    def _replace(self, cursor: QTextCursor, text: str) -> None:
        cursor.insertText(text)

    def _add_word(self, word: str) -> None:
        self.checker.add(word)
        self.highlighter.rehighlight()
