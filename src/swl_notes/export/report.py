"""Reception report by email (IDEA.md §4.14): subject, body and attachments of one listening.

Always in English, the language almost every international broadcaster reads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

from swl_notes.cat.levels import format_s_meter
from swl_notes.domain.formats import format_khz, listened_text
from swl_notes.export.data import Entry, Operator

LABEL_WIDTH = 11
QSL_ADDRESS_LINES = 4  # Settings → Listener → Physical QSL Address


@dataclass
class Report:
    to: list[str]
    subject: str
    body: str
    files: list[Path] = field(default_factory=list)


def _line(label: str, value: str) -> str:
    return f"{label + ':':<{LABEL_WIDTH}} {value}"


def detail_lines(entry: Entry) -> list[str]:
    """The facts of a listening, one "Label: value" per line (email report and posts)."""
    lst = entry.listening
    khz = format_khz(lst.freq_hz)
    when = lst.created_utc
    time_text = f"{when:%H:%M} UTC"
    if lst.listened_s:
        start = when - timedelta(seconds=lst.listened_s)
        time_text = f"{start:%H:%M}–{when:%H:%M} UTC ({listened_text(lst.listened_s)})"
    lines = [_line("Station", lst.station.strip() or "—"),
             _line("Date", f"{when:%Y-%m-%d} (UTC)"),
             _line("Time", time_text),
             _line("Frequency", f"{khz} kHz" + (f" ({entry.band_label})" if entry.band_label else ""))]
    if lst.mode:
        lines.append(_line("Mode", lst.mode))
    if lst.language.strip():
        lines.append(_line("Language", lst.language.strip()))
    if lst.sinpo:
        lines.append(_line("SINPO", lst.sinpo))
    if lst.s_avg_db is not None:
        level = f"{format_s_meter(lst.s_avg_db)} average"
        if lst.s_min_db is not None and lst.s_peak_db is not None:
            level += f" (min {format_s_meter(lst.s_min_db)}, peak {format_s_meter(lst.s_peak_db)})"
        lines.append(_line("Signal", level))
    if entry.radio:
        lines.append(_line("Receiver", entry.radio))
    if entry.antenna:
        lines.append(_line("Antenna", entry.antenna))
    loc = entry.location
    if loc:
        place = ", ".join(p for p in (loc.city, loc.province, loc.country) if p.strip())
        if loc.grid:
            place = f"{place} (grid {loc.grid})" if place else f"grid {loc.grid}"
        if place:
            lines.append(_line("Location", place))
    return lines


def qsl_address_lines(text: str, limit: int = QSL_ADDRESS_LINES) -> list[str]:
    """The non-empty lines of the QSL address, at most ``limit``."""
    return [line.strip() for line in (text or "").splitlines() if line.strip()][:limit]


def report_for(entry: Entry, operator: Operator, data_dir: Path, to: list[str] | None = None,
               person: str = "", station_name: str = "") -> Report:
    lst = entry.listening
    station = station_name or lst.station.strip() or "your station"
    khz = format_khz(lst.freq_hz)
    when = lst.created_utc
    subject = f"Reception report: {station}, {khz} kHz, {when:%Y-%m-%d %H%M} UTC"

    lines = detail_lines(entry)
    loc = entry.location

    files = [Path(data_dir) / a.rel_path for a in entry.attachments]
    files = [f for f in files if f.is_file()]
    greeting = f"Dear {person.strip()}," if person.strip() else f"Dear {station} team,"
    body = [greeting, "", "I am pleased to send you this reception report of your transmission:", ""]
    body += lines
    comments = lst.comments.strip()
    if comments:
        body += ["", "Programme details and comments:", comments]
    if files:
        kinds = []
        if any(a.kind == "audio" for a in entry.attachments):
            kinds.append("a recording")
        if any(a.kind == "image" for a in entry.attachments):
            kinds.append("images")
        if any(a.kind not in ("audio", "image") for a in entry.attachments):
            kinds.append("other files")
        body += ["", f"Attached: {' and '.join(kinds) or 'files'} of the reception ({len(files)} "
                 f"file{'s' if len(files) != 1 else ''})."]
    body += ["", "I would be grateful if you could confirm this report with a QSL card or eQSL."]
    address = qsl_address_lines(operator.qsl_address)
    if address:
        body += ["", "For a paper QSL card, my postal address is:", *(f"    {line}" for line in address)]
    body += ["", "Thank you for your programmes. Best regards / 73,"]
    name = f"{operator.first_name} {operator.last_name}".strip()
    if name:
        body.append(name)
    if operator.callsign.strip():
        body.append(operator.callsign.strip().upper())
    if loc and (loc.city or loc.country):
        body.append(", ".join(p for p in (loc.city, loc.country) if p.strip()))
    return Report(list(to or []), subject, "\n".join(body) + "\n", files)
