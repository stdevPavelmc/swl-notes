# SPDX-License-Identifier: GPL-3.0-or-later
"""Writing an export: the text file alone, or a .zip with it and the attachments (IDEA.md §6.1)."""

from __future__ import annotations

import zipfile
from pathlib import Path

from swl_notes import system
from swl_notes.export.data import ExportData


def write_text(path: Path, text: str, ascii_only: bool = False) -> None:
    """Atomic write (temporary file + rename), UTF-8 or ASCII, keeping the text's line ends."""
    path = Path(path)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(text.encode("ascii" if ascii_only else "utf-8"))
    system.replace(tmp, path)


def write_zip(path: Path, inner_name: str, text: str, data: ExportData, data_dir: Path,
              ascii_only: bool = False) -> list[str]:
    """``inner_name`` plus ``multimedia/…`` with every attachment. Returns the missing files."""
    path = Path(path)
    tmp = path.with_name(path.name + ".part")
    missing = []
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(inner_name, text.encode("ascii" if ascii_only else "utf-8"))
        for att in data.attachments:
            source = Path(data_dir) / att.rel_path
            if source.is_file():
                # FLAC, PNG and JPG are already compressed: store them as they are.
                zf.write(source, att.rel_path, compress_type=zipfile.ZIP_STORED)
            else:
                missing.append(att.rel_path)
    system.replace(tmp, path)
    return missing
