# SPDX-License-Identifier: GPL-3.0-or-later
"""What an export contains: the listenings of a scope, each with its session, place and equipment."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date

from swl_notes.db.store import Attachment, Listening, Session, Store
from swl_notes.domain.bands import band_by_code
from swl_notes.domain.formats import format_khz

ALL, YEAR, MONTH, SESSION, BAND, RANGE = "all", "year", "month", "session", "band", "range"


@dataclass(frozen=True)
class Scope:
    """Which listenings to export. ``first``/``last`` are inclusive UTC dates for RANGE."""

    kind: str = ALL
    year: int = 0
    month: int = 0
    session_id: int = 0
    band: str = ""
    first: date | None = None
    last: date | None = None
    needle: str = ""  # only what matches the tree search ("" = everything)


@dataclass
class Location:
    name: str = ""
    country: str = ""
    province: str = ""
    city: str = ""
    grid: str = ""

    @property
    def place(self) -> str:
        """``Camagüey, Cuba``: the city and country that are filled in, "" if neither is."""
        return ", ".join(p.strip() for p in (self.city, self.country) if p.strip())


@dataclass
class Entry:
    listening: Listening
    session: Session
    band_label: str
    band_service: str
    location: Location | None
    radio: str | None
    antenna: str | None
    attachments: list[Attachment] = field(default_factory=list)


@dataclass
class Operator:
    first_name: str = ""
    last_name: str = ""
    callsign: str = ""
    qsl_address: str = ""  # up to 4 lines, for paper QSL cards (Settings → Listener)


def operator_of(store: Store) -> Operator:
    op = store.get_operator()
    return Operator(op["first_name"], op["last_name"], op["callsign"], op["qsl_address"])


@dataclass
class ExportData:
    entries: list[Entry]
    operator: Operator

    def summary(self) -> dict[str, int]:
        return {
            "listenings": len(self.entries),
            "sessions": len({e.session.id for e in self.entries}),
            "bands": len({e.band_label for e in self.entries}),
            "radios": len({e.radio for e in self.entries if e.radio}),
            "antennas": len({e.antenna for e in self.entries if e.antenna}),
        }

    @property
    def attachments(self) -> list[Attachment]:
        return [a for e in self.entries for a in e.attachments]


def matches(lst: Listening, needle: str) -> bool:
    """Same rule as the tree's search box: station or kHz contains the text."""
    needle = needle.strip().lower().replace(",", ".")
    return not needle or needle in f"{lst.station} {format_khz(lst.freq_hz)}".lower()


def in_scope(lst: Listening, session: Session, scope: Scope) -> bool:
    when = lst.created_utc.astimezone(UTC)
    kind = scope.kind
    if kind == YEAR and when.year != scope.year:
        return False
    if kind == MONTH and (when.year, when.month) != (scope.year, scope.month):
        return False
    if kind in (SESSION, BAND) and session.id != scope.session_id:
        return False
    if kind == BAND and lst.band != scope.band:
        return False
    if kind == RANGE:
        day = when.date()
        if (scope.first and day < scope.first) or (scope.last and day > scope.last):
            return False
    return matches(lst, scope.needle)


def collect(store: Store, scope: Scope) -> ExportData:
    """Listenings of the scope in chronological order, with everything the formats need."""
    sessions = {s.id: s for s in store.sessions()}
    locations = {r["id"]: r for r in store.list_items("location", include_archived=True)}
    radios = store.names("radio")
    antennas = store.names("antenna")
    region = store.itu_region
    entries = []
    for lst in sorted(store.listenings(), key=lambda x: (x.created_utc, x.id)):
        session = sessions.get(lst.session_id)
        if session is None or not in_scope(lst, session, scope):
            continue
        band = band_by_code(lst.band, region)
        loc_row = locations.get(session.location_id)
        location = Location(loc_row["name"], loc_row["country"], loc_row["province"], loc_row["city"],
                            loc_row["grid_locator"] or "") if loc_row else None
        entries.append(Entry(lst, session, band.label, band.service, location,
                             radios.get(lst.radio_id), antennas.get(lst.antenna_id), store.attachments(lst.id)))
    return ExportData(entries, operator_of(store))


def entry_for(store: Store, listening_id: int) -> tuple[Entry, Operator] | None:
    """One listening with everything a report needs (the email report, IDEA.md §4.14)."""
    lst = store.get_listening(listening_id)
    if lst is None:
        return None
    session = store.get_session(lst.session_id)
    if session is None:
        return None
    band = band_by_code(lst.band, store.itu_region)
    loc_row = store.get_item("location", session.location_id) if session.location_id else None
    location = Location(loc_row["name"], loc_row["country"], loc_row["province"], loc_row["city"],
                        loc_row["grid_locator"] or "") if loc_row else None
    entry = Entry(lst, session, band.label, band.service, location, store.names("radio").get(lst.radio_id),
                  store.names("antenna").get(lst.antenna_id), store.attachments(lst.id))
    return entry, operator_of(store)
