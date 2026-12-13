# SPDX-License-Identifier: GPL-3.0-or-later
"""Location of the portable data folder (IDEA.md §8.1)."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

DB_NAME = "swl-notes.sqlite"
MEDIA_DIR = "multimedia"
ENV_DATA_DIR = "SWL_NOTES_DIR"
PERSONAL_DICT_NAME = "dictionary.txt"  # personal spelling words, portable with the log


def default_data_dir(windows: bool | None = None) -> Path:
    """The portable .zip's ``data`` folder; else ``%LOCALAPPDATA%\\swl-notes`` on Windows (not
    roaming: recordings are large), ``$XDG_DATA_HOME/swl-notes`` elsewhere."""
    from swl_notes.system import IS_WINDOWS, portable_data_dir

    portable = portable_data_dir()
    if portable is not None:
        return portable
    if IS_WINDOWS if windows is None else windows:
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return Path(base) / "swl-notes"
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return Path(base) / "swl-notes"


def resolve_data_dir(cli_value: str | None = None) -> Path:
    """``--data-dir`` wins, then ``$SWL_NOTES_DIR``, then :func:`default_data_dir`."""
    chosen = cli_value or os.environ.get(ENV_DATA_DIR)
    return Path(chosen).expanduser().resolve() if chosen else default_data_dir()


def ensure_data_dir(path: Path) -> Path:
    (path / MEDIA_DIR).mkdir(parents=True, exist_ok=True)
    return path


ATTACHMENT_TAGS = {"audio": "rec", "image": "img", "file": "file"}


def media_rel_path(listening_id: int, created_utc: datetime, kind: str, index: int, suffix: str) -> str:
    """Relative path of an attachment, e.g. ``multimedia/2026/02/01/L000123_rec1.flac``.

    ``kind`` is ``"audio"`` (``rec``), ``"image"`` (``img``) or ``"file"`` (``file``, any other
    document); ``suffix`` includes the dot.
    """
    tag = ATTACHMENT_TAGS[kind]
    day = created_utc.strftime("%Y/%m/%d")
    return f"{MEDIA_DIR}/{day}/L{listening_id:06d}_{tag}{index}{suffix.lower()}"
