# SPDX-License-Identifier: GPL-3.0-or-later
"""CSV export (IDEA.md §6.2): UTF-8, RFC 4180, one row per listening, English column names.

Every row is one physical line: comments with line breaks are joined with ``\\ `` (many
spreadsheets and tools break on quoted line breaks, although RFC 4180 allows them).
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from swl_notes.domain.formats import format_khz
from swl_notes.export.common import attachment_name, csv_comment, s_text, session_label
from swl_notes.export.data import ExportData

COLUMNS = ("date_utc", "time_utc", "listened_min", "freq_khz", "band", "mode", "station", "language", "sinpo",
           "s_avg", "s_now", "s_min", "s_peak", "location", "grid", "radio", "antenna", "session",
           "comments", "attachments")


@dataclass
class CsvOptions:
    delimiter: str = ","
    bom: bool = False
    s_as_db: bool = False  # S-meter values as dB relative to S9 instead of S7 / S9+10dB


def to_csv(data: ExportData, options: CsvOptions | None = None, with_media: bool = False) -> str:
    options = options or CsvOptions()
    out = io.StringIO()
    writer = csv.writer(out, delimiter=options.delimiter, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for e in data.entries:
        lst = e.listening
        s = lambda db: s_text(db, options.s_as_db)  # noqa: E731
        writer.writerow([
            lst.created_utc.strftime("%Y-%m-%d"), lst.created_utc.strftime("%H:%M"),
            "" if lst.listened_s is None else f"{lst.listened_s / 60:.1f}",
            format_khz(lst.freq_hz), e.band_label, lst.mode, lst.station, lst.language, lst.sinpo or "",
            s(lst.s_avg_db), s(lst.s_now_db), s(lst.s_min_db), s(lst.s_peak_db),
            e.location.name if e.location else "", e.location.grid if e.location else "",
            e.radio or "", e.antenna or "", session_label(e.session.started_utc), csv_comment(lst.comments),
            ";".join(attachment_name(a, with_media) for a in e.attachments),
        ])
    return ("﻿" if options.bom else "") + out.getvalue()
