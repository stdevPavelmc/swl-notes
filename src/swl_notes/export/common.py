# SPDX-License-Identifier: GPL-3.0-or-later
"""Small helpers shared by the export formats."""

from __future__ import annotations

from pathlib import PurePosixPath

from swl_notes.cat.levels import format_s_meter
from swl_notes.db.store import Attachment
from swl_notes.domain.formats import hhmm_z


def session_label(started) -> str:
    """``d1 21:02z``: the same short name as the tree's *Session d1, 21:02z*."""
    return f"d{started.day} {hhmm_z(started)}"


def s_text(db: float | None, as_db: bool = False) -> str:
    """``S7`` / ``S9+12dB``, or the dB relative to S9 (``-12``, ``+12``) for spreadsheets."""
    if db is None:
        return ""
    if as_db:
        value = round(db)
        return f"{value:+d}" if value else "0"
    return format_s_meter(db)


def one_line(text: str) -> str:
    """Comments on a single line: line breaks become `` / ``."""
    return " / ".join(part.strip() for part in text.strip().splitlines() if part.strip())


def csv_comment(text: str) -> str:
    """Comments on one CSV line: each line break becomes ``\\ `` and blank lines are dropped.

    ``"Weak.\\n\\nThen R. Rebelde.\\n"`` → ``Weak.\\ Then R. Rebelde.``
    """
    return "\\ ".join(line.strip() for line in text.splitlines() if line.strip())


def attachment_name(att: Attachment, with_media: bool) -> str:
    """``L000001_rec1.flac``, or its path inside the export .zip (``multimedia/2026/02/01/…``)."""
    return att.rel_path if with_media else PurePosixPath(att.rel_path).name
