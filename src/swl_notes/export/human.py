# SPDX-License-Identifier: GPL-3.0-or-later
"""Human Text export (IDEA.md §6.4): plain text to read, paste in a forum or send by e-mail."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby

from swl_notes.cat.levels import format_s_meter, s_units
from swl_notes.domain.formats import format_khz, listened_text
from swl_notes.export.common import one_line
from swl_notes.export.data import Entry, ExportData

MONTHS = {
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September",
           "October", "November", "December"),
    "es": ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
           "octubre", "noviembre", "diciembre"),
}
TEXTS = {
    "en": {"header": "RX session for {month} {day}, {year} from {hhmm} UTC",
           "legend": "Legend for the {what}:", "radios": "radios", "antennas": "antennas",
           "both": "radios/antennas", "radio": "Radio: {name}", "antenna": "Antenna: {name}"},
    "es": {"header": "Sesión RX del {day} de {month} de {year} desde las {hhmm} UTC",
           "legend": "Leyenda de {what}:", "radios": "los radios", "antennas": "las antenas",
           "both": "radios y antenas", "radio": "Radio: {name}", "antenna": "Antena: {name}"},
}
LANGUAGES = tuple(TEXTS)  # languages of the fixed texts; any other falls back to English


@dataclass
class HumanOptions:
    language: str = "en"  # fixed texts only; the user's data is never translated
    nominal: bool = False  # round to whole kHz and add the exact frequency at the end
    attachments: bool = False  # [rec 0:42] [img] at the end of each line


def level_text(entry: Entry) -> str:
    """60 s average (``S7``, ``S9+30dB``); ``S7-9`` when min…peak spans 2+ S units below S9+."""
    lst = entry.listening
    if lst.s_avg_db is None:
        return ""
    lo, hi = lst.s_min_db, lst.s_peak_db
    if lo is not None and hi is not None and hi <= 0:
        low_s, high_s = round(s_units(lo)), round(s_units(hi))
        if high_s - low_s >= 2:
            return f"S{low_s}-{high_s}"
    return format_s_meter(lst.s_avg_db)


def _codes(values: list[str | None], prefix: str) -> dict[str, str]:
    """``RA``, ``RB``… in order of first use in the session."""
    codes: dict[str, str] = {}
    for value in values:
        if value and value not in codes:
            codes[value] = prefix + chr(ord("A") + len(codes) % 26)
    return codes


def _attachments_text(entry: Entry) -> str:
    parts = []
    for att in entry.attachments:
        if att.kind == "audio":
            secs = int(round(att.duration_s or 0))
            parts.append(f"[rec {secs // 60}:{secs % 60:02d}]")
        else:
            parts.append("[img]" if att.kind == "image" else "[file]")
    return " ".join(parts)


def _session_block(entries: list[Entry], options: HumanOptions) -> list[str]:
    t = TEXTS.get(options.language, TEXTS["en"])
    months = MONTHS.get(options.language, MONTHS["en"])
    started = entries[0].session.started_utc
    lines = [t["header"].format(month=months[started.month - 1], day=started.day, year=started.year,
                                hhmm=started.strftime("%H%M")), ""]
    radios = _codes([e.radio for e in entries], "R")
    antennas = _codes([e.antenna for e in entries], "A")
    code_radios, code_antennas = len(radios) > 1, len(antennas) > 1
    if code_radios or code_antennas:
        what = t["both"] if code_radios and code_antennas else t["radios"] if code_radios else t["antennas"]
        lines += [t["legend"].format(what=what), ""]
        lines += [f"* [{c}]: {n}" for n, c in radios.items()] if code_radios else []
        lines += [f"* [{c}]: {n}" for n, c in antennas.items()] if code_antennas else []
        single = ([t["radio"].format(name=next(iter(radios)))] if radios and not code_radios else []) + (
            [t["antenna"].format(name=next(iter(antennas)))] if antennas and not code_antennas else [])
        if single:
            lines += ["", " · ".join(single)]
        lines.append("")
    elif radios or antennas:
        single = ([t["radio"].format(name=next(iter(radios)))] if radios else []) + (
            [t["antenna"].format(name=next(iter(antennas)))] if antennas else [])
        lines += [" · ".join(single), ""]

    def tag(e: Entry) -> str:
        parts = ([radios[e.radio]] if code_radios and e.radio else []) + (
            [antennas[e.antenna]] if code_antennas and e.antenna else [])
        return f"[{'/'.join(parts)}]" if parts else ""

    ordered = sorted(entries, key=lambda e: (e.listening.freq_hz, e.listening.created_utc))
    bands: dict[str, list[Entry]] = {}
    for e in ordered:
        bands.setdefault(e.band_label, []).append(e)
    for i, (label, band_entries) in enumerate(bands.items()):
        if i:
            lines.append("")
        lines += [label, "=" * len(label)]
        lines += [listening_line(e, tag(e), options) for e in band_entries]
    return lines


def listening_line(entry: Entry, tag: str, options: HumanOptions) -> str:
    lst = entry.listening
    khz = str(round(lst.freq_hz / 1000)) if options.nominal else format_khz(lst.freq_hz)
    station = lst.station + (f", {lst.language}" if lst.language.strip() else "")
    listened = f" ({listened_text(lst.listened_s)})" if lst.listened_s is not None else ""
    parts = [f"{khz} - {lst.created_utc.strftime('%H%M')}z{listened} - {station}", tag, level_text(entry),
             f"SINPO: {lst.sinpo}" if lst.sinpo else "", one_line(lst.comments)]
    if options.attachments:
        parts.append(_attachments_text(entry))
    if options.nominal and lst.freq_hz % 1000:
        parts.append(f"({lst.freq_hz / 1000:.3f} kHz)")
    return " ".join(p for p in parts if p)


def to_human(data: ExportData, options: HumanOptions | None = None) -> str:
    options = options or HumanOptions()
    blocks = []
    for _sid, group in groupby(sorted(data.entries, key=lambda e: (e.session.started_utc, e.session.id)),
                               key=lambda e: e.session.id):
        blocks.append("\n".join(_session_block(list(group), options)))
    return "\n\n\n".join(blocks) + ("\n" if blocks else "")
