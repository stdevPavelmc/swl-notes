# SPDX-License-Identifier: GPL-3.0-or-later
"""Attachments area and the big Record / Play buttons (IDEA.md §4.9, mockup main.png)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QFileInfo, QMimeData, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileIconProvider,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from swl_notes.db.store import Attachment
from swl_notes.domain.attachments import IMAGE_SUFFIXES, PendingFile
from swl_notes.domain.formats import hhmm_z


def mmss(seconds: float | None) -> str:
    seconds = int(round(seconds or 0))
    return f"{seconds // 60}:{seconds % 60:02d}"


@dataclass
class AttachmentEntry:
    """A saved attachment or a pending one, as shown in the list."""

    kind: str
    path: Path
    created_utc: datetime
    duration_s: float | None = None
    label: str | None = None
    number: int = 0  # 1-based among the entries of the same kind
    attachment: Attachment | None = None
    pending: PendingFile | None = None

    @property
    def saved(self) -> bool:
        return self.attachment is not None


def file_urls(mime: QMimeData | None) -> list[Path]:
    """Local files in a drop or in the clipboard (files copied in the file manager)."""
    paths = []
    for url in mime.urls() if mime is not None and mime.hasUrls() else []:
        if url.isLocalFile() and Path(url.toLocalFile()).is_file():
            paths.append(Path(url.toLocalFile()))
    return paths


def image_urls(mime: QMimeData | None) -> list[Path]:
    return [p for p in file_urls(mime) if p.suffix.lower() in IMAGE_SUFFIXES]


def has_image(mime: QMimeData | None) -> bool:
    """Image data (a screen capture) or image files: what the comments editor turns into attachments."""
    return mime is not None and (bool(image_urls(mime)) or mime.hasImage())


def has_attachable(mime: QMimeData | None) -> bool:
    """Image data or any local file: what the attachments area accepts."""
    return mime is not None and (bool(file_urls(mime)) or mime.hasImage())


def _audio_icon(size: QSize, color: QColor) -> QIcon:
    pix = QPixmap(size)
    pix.fill(QColor(color.red(), color.green(), color.blue(), 30))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(color, 2))
    path = QPainterPath()
    w, h = size.width(), size.height()
    path.moveTo(w * 0.2, h * 0.5)
    for i, x in enumerate((0.3, 0.4, 0.5, 0.6, 0.7, 0.8)):
        path.lineTo(w * x, h * (0.3 if i % 2 == 0 else 0.7))
    p.drawPath(path)
    p.end()
    return QIcon(pix)


class AttachmentsList(QListWidget):
    openRequested = Signal(object)  # AttachmentEntry
    deleteRequested = Signal(object)
    renameRequested = Signal(object)
    folderRequested = Signal(object)
    pasteRequested = Signal()
    addFilesRequested = Signal()
    imagesDropped = Signal(object)  # QMimeData: image data or any local files

    ICON = QSize(56, 36)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.entries: list[AttachmentEntry] = []
        self.setViewMode(QListView.ViewMode.ListMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setSpacing(6)
        self.setIconSize(self.ICON)
        self.setGridSize(QSize(250, 54))  # wide enough for "Recording #12" and "0:42 · 21:41z · FLAC"
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setMinimumHeight(64)  # grows with the window: the space the shorter comments left
        self.setAcceptDrops(True)
        self.setDragDropMode(QListWidget.DragDropMode.DropOnly)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.itemDoubleClicked.connect(lambda item: self.openRequested.emit(self.entry(item)))

    def title(self, entry: AttachmentEntry) -> str:
        if entry.label:
            return entry.label
        if entry.kind == "audio":
            return self.tr("Recording #{n}").format(n=entry.number)
        if entry.kind == "image":
            return self.tr("Image #{n}").format(n=entry.number)
        return self.tr("File #{n}").format(n=entry.number)

    def detail(self, entry: AttachmentEntry) -> str:
        parts = []
        if entry.kind == "audio" and entry.duration_s:
            parts.append(mmss(entry.duration_s))
        parts.append(hhmm_z(entry.created_utc))
        parts.append(entry.path.suffix.lstrip(".").upper())
        if not entry.saved:
            parts.append(self.tr("unsaved"))
        return " · ".join(parts)

    def set_entries(self, entries: list[AttachmentEntry]) -> None:
        current = self.current_entry()
        self.entries = entries
        self.clear()
        audio_color = self.palette().highlight().color()
        for entry in entries:
            item = QListWidgetItem(f"{self.title(entry)}\n{self.detail(entry)}")
            if entry.kind == "image":
                image = QImage(str(entry.path))
                if not image.isNull():
                    item.setIcon(QIcon(QPixmap.fromImage(image.scaled(
                        self.ICON, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))))
                    item.setToolTip(f"{entry.path.name} · {image.width()}×{image.height()}")
            elif entry.kind == "audio":
                item.setIcon(_audio_icon(self.ICON, audio_color))
                item.setToolTip(entry.path.name)
            else:
                item.setIcon(QFileIconProvider().icon(QFileInfo(str(entry.path))))
                item.setToolTip(entry.path.name)
            self.addItem(item)
            if current is not None and entry.path == current.path:
                self.setCurrentItem(item)

    def entry(self, item: QListWidgetItem | None) -> AttachmentEntry | None:
        row = self.row(item) if item is not None else -1
        return self.entries[row] if 0 <= row < len(self.entries) else None

    def current_entry(self) -> AttachmentEntry | None:
        return self.entry(self.currentItem())

    def build_menu(self, entry: AttachmentEntry | None) -> QMenu:
        """Right click: actions on the attachment under the cursor (if any), then Paste / Add files."""
        menu = QMenu(self)
        if entry is not None:
            menu.addAction(self.tr("Open"), lambda: self.openRequested.emit(entry))
            menu.addAction(self.tr("Rename…"), lambda: self.renameRequested.emit(entry))
            menu.addAction(self.tr("Open folder"), lambda: self.folderRequested.emit(entry))
            menu.addAction(self.tr("Delete…"), lambda: self.deleteRequested.emit(entry))
            menu.addSeparator()
        paste = menu.addAction(self.tr("Paste"), self.pasteRequested.emit)
        paste.setShortcut(QKeySequence(QKeySequence.StandardKey.Paste))
        paste.setEnabled(has_attachable(QApplication.clipboard().mimeData()))
        menu.addAction(self.tr("Add files…"), self.addFilesRequested.emit)
        return menu

    def _menu(self, pos) -> None:
        self.build_menu(self.entry(self.itemAt(pos))).exec(self.viewport().mapToGlobal(pos))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        entry = self.current_entry()
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and entry:
            self.deleteRequested.emit(entry)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and entry:
            self.openRequested.emit(entry)
        elif event.key() == Qt.Key.Key_F2 and entry:
            self.renameRequested.emit(entry)
        elif event.matches(QKeySequence.StandardKey.Paste):
            self.pasteRequested.emit()
        else:
            super().keyPressEvent(event)

    # Drops of files from the file manager, or image data from a browser.
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if has_attachable(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event) -> None:  # noqa: N802
        if has_attachable(event.mimeData()):
            self.imagesDropped.emit(event.mimeData())
            event.acceptProposedAction()


class AttachmentsArea(QFrame):
    """'Attachments (n)' header with Record and Image buttons, the list and a hint."""

    recordClicked = Signal()
    imageClicked = Signal()
    emailStationClicked = Signal()  # IDEA.md §4.14
    emailClicked = Signal()
    shareClicked = Signal(str)  # network (IDEA.md §4.15)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.title = QLabel()
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        self.record_button = QPushButton(self.tr("🎙 Record  Ctrl+R"))
        self.image_button = QPushButton(self.tr("📷 Image  Ctrl+I"))
        self.record_button.clicked.connect(self.recordClicked)
        self.image_button.clicked.connect(self.imageClicked)
        # The panel places the title above this area and the record button after the SINPO (IDEA.md §4.3),
        # so the list + side buttons match the comments block in height; Image heads the side column.
        self.list = AttachmentsList()
        self.hint = QLabel(self.tr("Double click: open · Del: delete\n"
                                   "Drag, paste (Ctrl+V) or right click to add\nscreen captures and files"))
        self.hint.setEnabled(False)
        # Email the report (IDEA.md §4.14): to the station from the Station Book, or with no recipient.
        self.email_station_button = QPushButton(self.tr("✉ Email Report to Station"))
        self.email_button = QPushButton(self.tr("✉ Email Report"))
        self.email_station_button.clicked.connect(self.emailStationClicked)
        self.email_button.clicked.connect(self.emailClicked)
        side = QVBoxLayout()
        side.addWidget(self.image_button)
        side.addWidget(self.email_station_button)
        side.addWidget(self.email_button)
        # Share on social networks: the post opens with the text; images and a video are ready to add.
        self.share_buttons: dict[str, QPushButton] = {}
        share_row = QHBoxLayout()
        share_row.setSpacing(2)
        for network, label in (("x", "𝕏"), ("facebook", "Facebook"), ("reddit", "Reddit"),
                               ("bluesky", "Bluesky"), ("mastodon", "Mastodon")):
            button = QPushButton(label)
            button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            button.setStyleSheet("padding: 2px 6px;")
            button.clicked.connect(lambda _=False, n=network: self.shareClicked.emit(n))
            self.share_buttons[network] = button
            share_row.addWidget(button)
        side.addLayout(share_row)
        side.addStretch(1)
        side.addWidget(self.hint)
        body = QHBoxLayout()
        body.addWidget(self.list, 1)
        body.addLayout(side)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(body, 1)
        self.set_entries([])

    def set_entries(self, entries: list[AttachmentEntry]) -> None:
        self.list.set_entries(entries)
        self.title.setText(self.tr("Attachments ({n})").format(n=len(entries)))


def transport_icon(kind: str, color: QColor, size: int = 22) -> QIcon:
    """Drawn symbols (fonts often lack ⏺): red dot for record, square for stop, triangle for play."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    m = size * 0.15
    if kind == "record":
        p.drawEllipse(int(m), int(m), int(size - 2 * m), int(size - 2 * m))
    elif kind == "stop":
        p.drawRoundedRect(int(m * 1.4), int(m * 1.4), int(size - 2.8 * m), int(size - 2.8 * m), 2, 2)
    else:
        path = QPainterPath()
        path.moveTo(m * 1.5, m)
        path.lineTo(size - m, size / 2)
        path.lineTo(m * 1.5, size - m)
        path.closeSubpath()
        p.drawPath(path)
    p.end()
    return QIcon(pix)


class TransportButton(QFrame):
    """A big button with a progress line: Record / Play (to the right of the display)."""

    clicked = Signal()
    menuRequested = Signal(object)  # global QPoint: right click (the list of recordings)
    RED = QColor("#e53935")

    def __init__(self, kind: str, parent=None) -> None:
        super().__init__(parent)
        self.kind = kind  # "record" or "play"
        self.button = QPushButton()
        self.button.setMinimumSize(118, 64)
        self.button.setIconSize(QSize(22, 22))
        self.button.clicked.connect(self.clicked)
        self.button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.button.customContextMenuRequested.connect(
            lambda pos: self.menuRequested.emit(self.button.mapToGlobal(pos)))
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setMaximumHeight(4)
        self.bar.setRange(0, 1000)
        self.bar.hide()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.button)
        layout.addWidget(self.bar)

    def show_state(self, line1: str, line2: str, progress: float | None = None, active: bool = False) -> None:
        self.button.setText(f"{line1}\n{line2}" if line1 else line2)
        if active:
            icon = transport_icon("stop", self.RED)
        elif self.kind == "record":
            icon = transport_icon("record", self.RED)
        else:
            icon = transport_icon("play", self.palette().buttonText().color())
        self.button.setIcon(icon)
        self.button.setStyleSheet("QPushButton { color: #e53935; font-weight: bold; }" if active else "")
        if progress is None:
            self.bar.hide()
        else:
            self.bar.show()
            self.bar.setValue(int(max(0.0, min(1.0, progress)) * 1000))
