# SPDX-License-Identifier: GPL-3.0-or-later
"""Backup of the whole data folder to a .zip (IDEA.md §8.1, ⚙ → General).

The database is copied with SQLite's online backup API, so the copy is consistent even with the
app open; then everything else in the folder (multimedia, dictionary, …) is added.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path

from swl_notes import system
from swl_notes.paths import DB_NAME

SKIP_DIRS = {".pending"}  # attachments of a listening not saved yet
SKIP_SUFFIXES = (".part", ".tmp", "-wal", "-shm", "-journal")


def backup_name(now) -> str:
    return f"swl-notes-backup_{now.strftime('%Y-%m-%d_%H%Mz')}.zip"


def files_to_back_up(data_dir: Path, exclude: Path | None = None) -> list[Path]:
    data_dir = Path(data_dir)
    found = []
    for root, dirs, files in os.walk(data_dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            path = Path(root) / name
            if name == DB_NAME and path.parent == data_dir:
                continue  # added from the consistent copy
            if name.endswith(SKIP_SUFFIXES) or (exclude and path.resolve() == exclude.resolve()):
                continue
            found.append(path)
    return found


def make_backup(conn: sqlite3.Connection, data_dir: Path, target: Path,
                progress: Callable[[int, int], None] | None = None) -> int:
    """Write the backup .zip to ``target``. Returns the number of files in it."""
    data_dir, target = Path(data_dir), Path(target)
    files = files_to_back_up(data_dir, exclude=target)
    tmp_zip = target.with_name(target.name + ".part")
    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / DB_NAME
        dest = sqlite3.connect(db_copy)
        try:
            conn.backup(dest)
        finally:
            dest.close()
        with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(db_copy, DB_NAME)
            for i, path in enumerate(files, 1):
                rel = path.relative_to(data_dir).as_posix()
                stored = path.suffix.lower() in (".flac", ".png", ".jpg", ".webp", ".mp3", ".ogg", ".opus")
                zf.write(path, rel, compress_type=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
                if progress:
                    progress(i, len(files))
    system.replace(tmp_zip, target)
    return len(files) + 1
