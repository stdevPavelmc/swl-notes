"""Station Book (IDEA.md §4.14): who to write to for a reception report.

A book of stations with a contact person, emails, a postal address, notes and aliases (short
forms and typos: *R. Romania Int.*, *RRI*). It is separate from the station names typed in the
listenings, which it never changes: a listening finds its book station by name or alias.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from swl_notes.db.store import Store

EMAIL_SEPARATOR = ", "
EMAIL = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
_UNSURE = re.compile(r"\{[^}]*\}|\?+")  # "Voice of Turkey?", "Radio Libre {maybe}"


def normalize(name: str) -> str:
    """For matching only: case-folded, without ``?`` / ``{maybe}`` doubts and extra spaces."""
    return re.sub(r"\s+", " ", _UNSURE.sub(" ", name)).strip().casefold()


def split_emails(text: str) -> list[str]:
    return [e.strip() for e in re.split(r"[,;\s]+", text or "") if e.strip()]


def join_emails(emails: list[str]) -> str:
    return EMAIL_SEPARATOR.join(dict.fromkeys(e.strip() for e in emails if e.strip()))


def split_aliases(text: str) -> list[str]:
    """One alias per line (aliases may contain commas: *WTWW Lebanon, TN*)."""
    return list(dict.fromkeys(a.strip() for a in (text or "").splitlines() if a.strip()))


@dataclass
class BookStation:
    id: int | None = None
    name: str = ""
    person: str = ""
    emails: list[str] = field(default_factory=list)
    address1: str = ""
    address2: str = ""
    notes: str = ""
    aliases: list[str] = field(default_factory=list)

    def bad_emails(self) -> list[str]:
        return [e for e in self.emails if not EMAIL.match(e)]


class StationBookError(ValueError):
    pass


class StationBook:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.conn = store.conn

    # -- reading --------------------------------------------------------------------------------
    def _aliases(self, station_id: int) -> list[str]:
        rows = self.conn.execute("SELECT alias FROM station_alias WHERE station_id = ? ORDER BY id",
                                 (station_id,)).fetchall()
        return [r[0] for r in rows]

    def _from_row(self, row) -> BookStation:
        return BookStation(row["id"], row["name"], row["person"], split_emails(row["emails"]),
                           row["address1"], row["address2"], row["notes"], self._aliases(row["id"]))

    def stations(self) -> list[BookStation]:
        """All of them, alphabetically."""
        rows = self.conn.execute("SELECT * FROM station_book ORDER BY name COLLATE NOCASE").fetchall()
        return [self._from_row(r) for r in rows]

    def get(self, station_id: int) -> BookStation | None:
        row = self.conn.execute("SELECT * FROM station_book WHERE id = ?", (station_id,)).fetchone()
        return self._from_row(row) if row else None

    def find(self, name: str) -> BookStation | None:
        """The book station for a name typed in a listening: by its name or one of its aliases."""
        wanted = normalize(name)
        if not wanted:
            return None
        for station in self.stations():
            if wanted == normalize(station.name) or any(wanted == normalize(a) for a in station.aliases):
                return station
        return None

    # -- writing --------------------------------------------------------------------------------
    def save(self, station: BookStation) -> int:
        """Insert or update; returns the id. The name must be unique (ignoring case)."""
        name = station.name.strip()
        if not name:
            raise StationBookError("the station needs a name")
        clash = self.conn.execute("SELECT id FROM station_book WHERE name = ? COLLATE NOCASE AND id IS NOT ?",
                                  (name, station.id)).fetchone()
        if clash:
            raise StationBookError(f"'{name}' is already in the book")
        values = (name, station.person.strip(), join_emails(station.emails), station.address1.strip(),
                  station.address2.strip(), station.notes.rstrip())
        aliases = [a for a in dict.fromkeys(a.strip() for a in station.aliases)
                   if a and a.casefold() != name.casefold()]
        with self.conn:
            self.conn.execute("BEGIN")
            if station.id is None:
                station_id = self.conn.execute(
                    "INSERT INTO station_book (name, person, emails, address1, address2, notes)"
                    " VALUES (?, ?, ?, ?, ?, ?)", values).lastrowid
            else:
                station_id = station.id
                self.conn.execute("UPDATE station_book SET name = ?, person = ?, emails = ?, address1 = ?,"
                                  " address2 = ?, notes = ? WHERE id = ?", (*values, station_id))
                self.conn.execute("DELETE FROM station_alias WHERE station_id = ?", (station_id,))
            self.conn.executemany("INSERT INTO station_alias (station_id, alias) VALUES (?, ?)",
                                  [(station_id, a) for a in aliases])
        station.id = station_id
        return station_id

    def delete(self, station_id: int) -> None:
        with self.conn:
            self.conn.execute("BEGIN")
            self.conn.execute("DELETE FROM station_alias WHERE station_id = ?", (station_id,))
            self.conn.execute("DELETE FROM station_book WHERE id = ?", (station_id,))

    def merge(self, alias_id: int, into_id: int) -> BookStation:
        """*Merge / Alias*: ``alias_id`` is erased; its name and aliases become aliases of ``into_id``.

        Emails it had that the real station lacks are kept, and its notes (if any) are appended.
        """
        if alias_id == into_id:
            raise StationBookError("a station cannot be merged into itself")
        alias, into = self.get(alias_id), self.get(into_id)
        if alias is None or into is None:
            raise StationBookError("station not found")
        into.aliases = list(dict.fromkeys(into.aliases + [alias.name] + alias.aliases))
        into.emails = list(dict.fromkeys(into.emails + alias.emails))
        for attr in ("person", "address1", "address2"):
            if not getattr(into, attr) and getattr(alias, attr):
                setattr(into, attr, getattr(alias, attr))
        if alias.notes.strip() and alias.notes.strip() not in into.notes:
            into.notes = (into.notes.rstrip() + "\n\n" if into.notes.strip() else "") + alias.notes.strip()
        self.delete(alias_id)
        self.save(into)
        return into

    def add_names(self, names: list[str]) -> int:
        """Add stations by name (e.g. from the log) unless the book already knows them. Returns how many."""
        added = 0
        for name in names:
            clean = re.sub(r"\s+", " ", _UNSURE.sub(" ", name)).strip()
            if clean and self.find(clean) is None:
                self.save(BookStation(name=clean))
                added += 1
        return added
