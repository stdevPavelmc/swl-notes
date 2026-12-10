# SPDX-License-Identifier: GPL-3.0-or-later
"""Attachments of a listening: recordings and images (IDEA.md §4.9, §8.1).

New attachments are written to disk at once, in ``multimedia/.pending/``, because the listening
they belong to may not exist yet. Saving the listening *commits* them: each file moves to its
systematic place (``multimedia/YYYY/MM/DD/L000123_rec1.flac``) and gets its database row.
Discarding sends them to the trash. Files left in ``.pending`` by a crash are offered again the
next time the app starts.
"""

from __future__ import annotations

import os
import re
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable

from swl_notes.db.store import Attachment, Store
from swl_notes.domain.deletion import DeletionPlan, DeletionResult, DeletionService, qt_move_to_trash
from swl_notes.domain.formats import utc_now
from swl_notes.paths import ATTACHMENT_TAGS, MEDIA_DIR, media_rel_path

PENDING_DIR = f"{MEDIA_DIR}/.pending"
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff")
AUDIO_SUFFIX = ".flac"  # what the app records
AUDIO_SUFFIXES = (".flac", ".wav", ".ogg", ".oga", ".opus", ".mp3")  # playable when added from the PC


def kind_for(path: Path) -> str:
    """'audio', 'image' or 'file' (anything else: PDF, text, logs…), by the file's extension."""
    suffix = path.suffix.lower()
    if suffix in AUDIO_SUFFIXES:
        return "audio"
    if suffix in IMAGE_SUFFIXES:
        return "image"
    return "file"


def audio_info(path: Path) -> tuple[float | None, int | None]:
    """(duration in seconds, sample rate) of an audio file, (None, None) if unreadable."""
    try:
        import soundfile

        info = soundfile.info(str(path))
        return info.frames / info.samplerate, info.samplerate
    except Exception:  # noqa: BLE001 - a damaged file must not break the panel
        return None, None


@dataclass
class PendingFile:
    """An attachment written to disk but not yet tied to a saved listening."""

    path: Path
    kind: str
    created_utc: datetime
    duration_s: float | None = None
    sample_rate: int | None = None
    label: str | None = None
    key: str = field(default_factory=lambda: uuid.uuid4().hex)


class AttachmentService:
    def __init__(self, store: Store, data_dir: Path, trash: Callable[[Path], bool] = qt_move_to_trash,
                 clock: Callable[[], datetime] = utc_now) -> None:
        self.store = store
        self.data_dir = Path(data_dir)
        self.trash = trash
        self.clock = clock
        self.deleter = DeletionService(store, self.data_dir, trash)

    @property
    def pending_dir(self) -> Path:
        path = self.data_dir / PENDING_DIR
        path.mkdir(parents=True, exist_ok=True)
        return path

    def absolute(self, attachment: Attachment) -> Path:
        return self.data_dir / attachment.rel_path

    def _pending_name(self, suffix: str) -> Path:
        stamp = self.clock().strftime("%Y%m%d-%H%M%S")
        return self.pending_dir / f"{stamp}-{uuid.uuid4().hex[:6]}{suffix.lower()}"

    # -- creating pending files -----------------------------------------------------
    def new_recording_path(self) -> Path:
        return self._pending_name(AUDIO_SUFFIX)

    def recording_done(self, path: Path, seconds: float, sample_rate: int) -> PendingFile:
        return PendingFile(Path(path), "audio", self.clock(), seconds, sample_rate)

    def add_file(self, source: Path) -> PendingFile:
        """Copy any file from the PC into the pending folder; its file name becomes the label.

        Images and audio are recognised by extension (thumbnail, playback); anything else is a
        plain *file* attachment opened with the system's application.
        """
        source = Path(source)
        if not source.is_file():
            raise ValueError(f"not a file: {source.name}")
        kind = kind_for(source)
        suffix = source.suffix.lower()
        target = self._pending_name(".jpg" if suffix == ".jpeg" else suffix)
        shutil.copyfile(source, target)
        duration, rate = audio_info(target) if kind == "audio" else (None, None)
        return PendingFile(target, kind, self.clock(), duration, rate, label=source.name)

    add_image_file = add_file  # images are just files with a thumbnail

    def add_image_bytes(self, data: bytes, suffix: str = ".png", label: str | None = None) -> PendingFile:
        """A pasted or dropped image (already encoded)."""
        target = self._pending_name(suffix)
        target.write_bytes(data)
        return PendingFile(target, "image", self.clock(), label=label)

    def recover_pending(self) -> list[PendingFile]:
        """Files left in .pending (the app closed before the listening was saved)."""
        folder = self.data_dir / PENDING_DIR
        if not folder.is_dir():
            return []
        found = []
        for path in sorted(folder.iterdir()):
            kind = kind_for(path)
            if not path.is_file() or path.stat().st_size == 0 or path.name.endswith(".tmp"):
                continue
            created = datetime.fromtimestamp(path.stat().st_mtime, UTC).replace(microsecond=0)
            duration, rate = audio_info(path) if kind == "audio" else (None, None)
            found.append(PendingFile(path, kind, created, duration, rate))
        return found

    # -- commit / discard -----------------------------------------------------------
    def commit(self, listening_id: int, files: list[PendingFile]) -> list[int]:
        """Move pending files to their final place and record them. Returns the attachment ids."""
        listening = self.store.get_listening(listening_id)
        if listening is None:
            raise ValueError(f"no listening {listening_id}")
        moved: list[tuple[Path, Path]] = []
        ids: list[int] = []
        try:
            with self.store.transaction():
                for f in files:
                    index = self._next_index(listening_id, listening.created_utc, f.kind)
                    suffix = f.path.suffix
                    rel = media_rel_path(listening_id, listening.created_utc, f.kind, index, suffix)
                    target = self.data_dir / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(f.path, target)
                    moved.append((target, f.path))
                    att_id = self.store.add_attachment(listening_id, f.kind, rel, f.created_utc,
                                                       f.duration_s, f.sample_rate)
                    if f.label:
                        self.store.set_attachment_label(att_id, f.label)
                    ids.append(att_id)
        except BaseException:
            for target, original in reversed(moved):  # put the files back: the rows were rolled back
                if target.exists():
                    os.replace(target, original)
            raise
        return ids

    def _next_index(self, listening_id: int, created_utc: datetime, kind: str) -> int:
        """Next free number, also skipping files still on disk (a deleted one whose trash failed)."""
        index = self.store.next_attachment_index(listening_id, kind)
        folder = (self.data_dir / media_rel_path(listening_id, created_utc, kind, 1, ".x")).parent
        tag = ATTACHMENT_TAGS[kind]
        pattern = re.compile(rf"^L{listening_id:06d}_{tag}(\d+)\.")
        if folder.is_dir():
            for name in os.listdir(folder):
                match = pattern.match(name)
                if match:
                    index = max(index, int(match.group(1)) + 1)
        return index

    def discard(self, files: list[PendingFile]) -> list[Path]:
        """Send pending files to the trash. Returns those that could not be trashed."""
        failed = []
        for f in files:
            if f.path.exists() and not self.trash(f.path):
                failed.append(f.path)
        return failed

    # -- saved attachments ----------------------------------------------------------
    def plan_delete(self, attachment_id: int) -> DeletionPlan:
        return self.deleter.plan_attachment(attachment_id)

    def delete(self, plan: DeletionPlan) -> DeletionResult:
        return self.deleter.execute(plan)

    def rename(self, attachment_id: int, label: str | None) -> None:
        self.store.set_attachment_label(attachment_id, (label or "").strip() or None)
