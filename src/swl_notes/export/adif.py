# SPDX-License-Identifier: GPL-3.0-or-later
"""ADIF 3.1 export (IDEA.md §6.3): ``.adi`` (ASCII tags) and ``.adx`` (XML, UTF-8).

Each listening is one record marked ``SWL=Y``; the station's name goes in ``CALL`` because
broadcasters have no callsign. What ADIF has no field for goes in ``APP_SWLNOTES_*`` fields.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from xml.sax.saxutils import escape

from swl_notes import __version__
from swl_notes.domain.bands import AMATEUR
from swl_notes.export.common import attachment_name, one_line, session_label
from swl_notes.export.data import Entry, ExportData

ADIF_VERSION = "3.1.5"
PROGRAM_ID = "SWL Notes"
APP_ID = "SWLNOTES"
ADIF_MODES = {"AM": ("AM", ""), "FM": ("FM", ""), "CW": ("CW", ""), "LSB": ("SSB", "LSB"), "USB": ("SSB", "USB")}
# Fields with an *_INTL twin (UTF-8, only in .adx).
INTL = {"COMMENT", "NOTES", "MY_CITY", "MY_COUNTRY", "MY_RIG", "MY_ANTENNA", "MY_NAME"}


@dataclass
class Field:
    name: str
    value: str
    app: bool = False  # APP_SWLNOTES_<name>
    app_type: str = "S"  # S = string, N = number, M = multiline (ADX TYPE attribute)


def ascii_text(text: str) -> str:
    """ADI is ASCII: accents are dropped (*Radio Martí* → *Radio Marti*), other letters become ``?``."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return plain.encode("ascii", "replace").decode("ascii")


def _mhz(freq_hz: int) -> str:
    return f"{freq_hz / 1e6:.6f}".rstrip("0").rstrip(".")


def _db(value: float | None) -> str:
    return "" if value is None else f"{value:.1f}".rstrip("0").rstrip(".")


def fields_for(entry: Entry, data: ExportData, with_media: bool = False) -> list[Field]:
    lst = entry.listening
    saved = lst.created_utc
    # With a listened time, the log covers from tuning in (TIME_ON) to saving (TIME_OFF).
    when = saved - timedelta(seconds=lst.listened_s) if lst.listened_s else saved
    f = [Field("QSO_DATE", when.strftime("%Y%m%d")), Field("TIME_ON", when.strftime("%H%M%S"))]
    if lst.listened_s:
        f += [Field("QSO_DATE_OFF", saved.strftime("%Y%m%d")), Field("TIME_OFF", saved.strftime("%H%M%S"))]
    f += [Field("CALL", lst.station), Field("SWL", "Y"), Field("FREQ", _mhz(lst.freq_hz))]
    if entry.band_service == AMATEUR:
        f.append(Field("BAND", entry.band_label))
    mode, submode = ADIF_MODES.get(lst.mode.strip().upper(), ("", ""))
    if mode:
        f.append(Field("MODE", mode))
    if submode:
        f.append(Field("SUBMODE", submode))
    if lst.sinpo:
        f.append(Field("RST_RCVD", lst.sinpo))
    if lst.comments.strip():
        f.append(Field("COMMENT", one_line(lst.comments)))
        if "\n" in lst.comments.strip():
            f.append(Field("NOTES", lst.comments.strip().replace("\r\n", "\n").replace("\n", "\r\n")))
    op = data.operator
    if op.callsign:
        f += [Field("STATION_CALLSIGN", op.callsign.upper()), Field("OPERATOR", op.callsign.upper())]
    name = f"{op.first_name} {op.last_name}".strip()
    if name:
        f.append(Field("MY_NAME", name))
    loc = entry.location
    if loc:
        if loc.grid:
            f.append(Field("MY_GRIDSQUARE", loc.grid))
        if loc.city:
            f.append(Field("MY_CITY", loc.city))
        if loc.country:
            f.append(Field("MY_COUNTRY", loc.country))
    if entry.radio:
        f.append(Field("MY_RIG", entry.radio))
    if entry.antenna:
        f.append(Field("MY_ANTENNA", entry.antenna))
    # Application-defined fields: what ADIF does not cover.
    app = [Field("STATION", lst.station), Field("LANGUAGE", lst.language), Field("MODE", lst.mode),
           Field("BAND", entry.band_label), Field("SESSION", session_label(entry.session.started_utc))]
    for key, value in (("S_AVG", lst.s_avg_db), ("S_NOW", lst.s_now_db), ("S_MIN", lst.s_min_db),
                       ("S_PEAK", lst.s_peak_db)):
        app.append(Field(key, _db(value), app_type="N"))
    if loc and loc.province:  # ADIF's MY_STATE is a coded subdivision, not free text
        app.append(Field("PROVINCE", loc.province))
    if loc and loc.name:
        app.append(Field("LOCATION", loc.name))
    if entry.attachments:
        app.append(Field("ATTACHMENTS", ";".join(attachment_name(a, with_media) for a in entry.attachments)))
    f += [Field(x.name, x.value, app=True, app_type=x.app_type) for x in app if x.value]
    return f


def _adi_tag(name: str, value: str) -> str:
    return f"<{name}:{len(value)}>{value}"


def to_adi(data: ExportData, now: datetime, with_media: bool = False) -> str:
    lines = [f"SWL Notes {__version__} export - {len(data.entries)} listenings",
             _adi_tag("ADIF_VER", ADIF_VERSION), _adi_tag("PROGRAMID", PROGRAM_ID),
             _adi_tag("PROGRAMVERSION", __version__), _adi_tag("CREATED_TIMESTAMP", now.strftime("%Y%m%d %H%M%S")),
             "<EOH>", ""]
    for entry in data.entries:
        tags = []
        for fld in fields_for(entry, data, with_media):
            name = f"APP_{APP_ID}_{fld.name}" if fld.app else fld.name
            tags.append(_adi_tag(name, ascii_text(fld.value)))
        lines.append(" ".join(tags) + " <EOR>")
    return "\r\n".join(lines) + "\r\n"


def to_adx(data: ExportData, now: datetime, with_media: bool = False) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<ADX>", "  <HEADER>",
           f"    <ADIF_VER>{ADIF_VERSION}</ADIF_VER>", f"    <PROGRAMID>{PROGRAM_ID}</PROGRAMID>",
           f"    <PROGRAMVERSION>{__version__}</PROGRAMVERSION>",
           f"    <CREATED_TIMESTAMP>{now.strftime('%Y%m%d %H%M%S')}</CREATED_TIMESTAMP>",
           "  </HEADER>", "  <RECORDS>"]
    for entry in data.entries:
        out.append("    <RECORD>")
        for fld in fields_for(entry, data, with_media):
            if fld.app:
                out.append(f'      <APP PROGRAMID="{APP_ID}" FIELDNAME="{fld.name}" TYPE="{fld.app_type}">'
                           f"{escape(fld.value)}</APP>")
                continue
            plain = ascii_text(fld.value)
            out.append(f"      <{fld.name}>{escape(plain)}</{fld.name}>")
            if fld.name in INTL and plain != fld.value:
                out.append(f"      <{fld.name}_INTL>{escape(fld.value)}</{fld.name}_INTL>")
        out.append("    </RECORD>")
    out += ["  </RECORDS>", "</ADX>"]
    return "\n".join(out) + "\n"
