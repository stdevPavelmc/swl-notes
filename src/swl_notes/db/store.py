# SPDX-License-Identifier: GPL-3.0-or-later
"""Repository over the SQLite database. Times are UTC-aware ``datetime`` objects."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, fields
from datetime import datetime

from swl_notes.domain.bands import REGIONS, band_for
from swl_notes.domain.formats import from_db, to_db
from swl_notes.paths import ATTACHMENT_TAGS

UNID = "UNID"


@dataclass
class Session:
    id: int
    started_utc: datetime
    location_id: int | None
    radio_id: int | None
    antenna_id: int | None
    audio_input: str | None
    forced: bool


@dataclass
class Listening:
    id: int
    session_id: int
    created_utc: datetime
    updated_utc: datetime | None
    freq_hz: int
    band: str
    mode: str
    station: str
    language: str
    radio_id: int | None
    antenna_id: int | None
    s_avg_db: float | None
    s_now_db: float | None
    s_min_db: float | None
    s_peak_db: float | None
    sinpo: str | None
    comments: str
    copied_from_id: int | None
    listened_s: int | None = None  # from tuning in to saving (None: logged before this existed)


@dataclass
class Attachment:
    id: int
    listening_id: int
    kind: str
    rel_path: str
    created_utc: datetime
    duration_s: float | None
    sample_rate: int | None
    label: str | None = None


@dataclass(frozen=True)
class StationCandidate:
    station: str
    freq_hz: int  # the closest frequency at which it was logged
    last_utc: datetime  # most recent listening of this station within tolerance
    mode: str  # mode and language of that most recent listening
    language: str


# Listening columns the caller may set (everything except id, session, times and band).
LISTENING_FIELDS = (
    "freq_hz", "mode", "station", "language", "radio_id", "antenna_id",
    "s_avg_db", "s_now_db", "s_min_db", "s_peak_db", "sinpo", "comments", "copied_from_id", "listened_s",
)


def _session(row: sqlite3.Row) -> Session:
    return Session(
        id=row["id"], started_utc=from_db(row["started_utc"]), location_id=row["location_id"],
        radio_id=row["radio_id"], antenna_id=row["antenna_id"], audio_input=row["audio_input"],
        forced=bool(row["forced"]),
    )


def _listening(row: sqlite3.Row) -> Listening:
    data = {f.name: row[f.name] for f in fields(Listening)}
    data["created_utc"] = from_db(data["created_utc"])
    data["updated_utc"] = from_db(data["updated_utc"]) if data["updated_utc"] else None
    return Listening(**data)


def _attachment(row: sqlite3.Row) -> Attachment:
    data = {f.name: row[f.name] for f in fields(Attachment)}
    data["created_utc"] = from_db(data["created_utc"])
    return Attachment(**data)


class Store:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        if self.conn.in_transaction:  # nested: join the outer transaction
            yield self.conn
            return
        self.conn.execute("BEGIN")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    # -- settings -----------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def get_int_setting(self, key: str, default: int) -> int:
        value = self.get_setting(key)
        try:
            return int(value) if value is not None else default
        except ValueError:
            return default

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO setting (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )

    # -- configuration lists ------------------------------------------------
    def get_operator(self) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM operator WHERE id = 1").fetchone()

    def update_operator(self, **values: str) -> None:
        allowed = {"first_name", "last_name", "callsign", "ui_language", "qsl_address"}
        if not values.keys() <= allowed:
            raise ValueError(f"unknown operator fields: {set(values) - allowed}")
        sets = ", ".join(f"{k} = ?" for k in values)
        self.conn.execute(f"UPDATE operator SET {sets} WHERE id = 1", tuple(values.values()))

    @property
    def itu_region(self) -> str:
        return self.conn.execute("SELECT itu_region FROM operator WHERE id = 1").fetchone()["itu_region"]

    def set_itu_region(self, region: str) -> int:
        """Change the listener's ITU region and recompute the band of every listening.

        Returns how many listenings changed band.
        """
        if region not in REGIONS:
            raise ValueError(f"unknown ITU region: {region!r}")
        changed = 0
        with self.transaction():
            self.conn.execute("UPDATE operator SET itu_region = ? WHERE id = 1", (region,))
            for row in self.conn.execute("SELECT id, freq_hz, band FROM listening").fetchall():
                band = band_for(row["freq_hz"], region).code
                if band != row["band"]:
                    self.conn.execute("UPDATE listening SET band = ? WHERE id = ?", (band, row["id"]))
                    changed += 1
        return changed

    def _insert(self, table: str, values: dict) -> int:
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        return self.conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(values.values())).lastrowid

    def add_location(self, name: str, **values) -> int:
        return self._insert("location", {"name": name, **values})

    def add_radio(self, name: str, **values) -> int:
        return self._insert("radio", {"name": name, **values})

    def add_antenna(self, name: str, **values) -> int:
        return self._insert("antenna", {"name": name, **values})

    def list_items(self, table: str, include_archived: bool = False) -> list[sqlite3.Row]:
        if table not in {"location", "radio", "antenna"}:
            raise ValueError(table)
        where = "" if include_archived else "WHERE archived = 0"
        return self.conn.execute(f"SELECT * FROM {table} {where} ORDER BY name COLLATE NOCASE").fetchall()

    ITEM_COLUMNS = {
        "location": {"name", "country", "province", "city", "grid_locator", "archived"},
        "radio": {"name", "has_cat", "cat_backend", "hamlib_model", "serial_port", "baud", "data_bits",
                  "stop_bits", "parity", "handshake", "civ_address", "rigctld_host", "rigctld_port",
                  "poll_freq_ms", "poll_level_ms", "debounce_ms", "timeout_ms", "retry",
                  "write_delay_ms", "post_write_delay_ms", "cat_protocol", "s9_dbfs", "archived"},
        "antenna": {"name", "notes", "archived"},
    }

    def get_item(self, table: str, item_id: int) -> sqlite3.Row | None:
        if table not in self.ITEM_COLUMNS:
            raise ValueError(table)
        return self.conn.execute(f"SELECT * FROM {table} WHERE id = ?", (item_id,)).fetchone()

    def save_item(self, table: str, item_id: int | None, values: dict) -> int:
        """Insert (``item_id`` None) or update a location, radio or antenna. Returns its id."""
        if table not in self.ITEM_COLUMNS:
            raise ValueError(table)
        unknown = set(values) - self.ITEM_COLUMNS[table]
        if unknown:
            raise ValueError(f"unknown {table} fields: {unknown}")
        if item_id is None:
            return self._insert(table, values)
        if values:
            sets = ", ".join(f"{k} = ?" for k in values)
            self.conn.execute(f"UPDATE {table} SET {sets} WHERE id = ?", (*values.values(), item_id))
        return item_id

    def set_archived(self, table: str, item_id: int, archived: bool = True) -> None:
        if table not in {"location", "radio", "antenna"}:
            raise ValueError(table)
        self.conn.execute(f"UPDATE {table} SET archived = ? WHERE id = ?", (int(archived), item_id))

    # -- sessions -----------------------------------------------------------
    def create_session(
        self,
        started_utc: datetime,
        location_id: int | None = None,
        radio_id: int | None = None,
        antenna_id: int | None = None,
        audio_input: str | None = None,
        forced: bool = False,
    ) -> int:
        return self._insert("session", {
            "started_utc": to_db(started_utc), "location_id": location_id, "radio_id": radio_id,
            "antenna_id": antenna_id, "audio_input": audio_input, "forced": int(forced),
        })

    def get_session(self, session_id: int) -> Session | None:
        row = self.conn.execute("SELECT * FROM session WHERE id = ?", (session_id,)).fetchone()
        return _session(row) if row else None

    def sessions(self) -> list[Session]:
        rows = self.conn.execute("SELECT * FROM session ORDER BY started_utc, id").fetchall()
        return [_session(r) for r in rows]

    def latest_session_with_activity(self) -> tuple[Session, datetime] | None:
        """The session with the most recent activity (last listening, or start if it has none)."""
        row = self.conn.execute(
            """SELECT s.*, COALESCE(MAX(l.created_utc), s.started_utc) AS activity
               FROM session s LEFT JOIN listening l ON l.session_id = s.id
               GROUP BY s.id ORDER BY activity DESC, s.id DESC LIMIT 1"""
        ).fetchone()
        return (_session(row), from_db(row["activity"])) if row else None

    def session_span(self, session_id: int) -> tuple[datetime, datetime, int]:
        """(start, last activity, listenings) of a session; activity is the start when it is empty."""
        row = self.conn.execute(
            """SELECT s.started_utc, COALESCE(MAX(l.created_utc), s.started_utc) AS activity, COUNT(l.id) AS n
               FROM session s LEFT JOIN listening l ON l.session_id = s.id WHERE s.id = ? GROUP BY s.id""",
            (session_id,),
        ).fetchone()
        if row is None:
            raise KeyError(session_id)
        return from_db(row["started_utc"]), from_db(row["activity"]), row["n"]

    def merge_sessions(self, keep_id: int, remove_id: int) -> int:
        """Move every listening of ``remove_id`` into ``keep_id`` and delete ``remove_id``."""
        with self.transaction():
            moved = self.conn.execute("UPDATE listening SET session_id = ? WHERE session_id = ?",
                                      (keep_id, remove_id)).rowcount
            self.conn.execute("DELETE FROM session WHERE id = ?", (remove_id,))
        return moved

    def delete_empty_forced_sessions(self) -> int:
        cur = self.conn.execute(
            "DELETE FROM session WHERE forced = 1 AND NOT EXISTS (SELECT 1 FROM listening l WHERE l.session_id = session.id)"
        )
        return cur.rowcount

    # -- listenings ---------------------------------------------------------
    def add_listening(self, session_id: int, created_utc: datetime, freq_hz: int, **values) -> int:
        unknown = set(values) - set(LISTENING_FIELDS)
        if unknown:
            raise ValueError(f"unknown listening fields: {unknown}")
        values.setdefault("station", UNID)
        if not str(values["station"]).strip():
            values["station"] = UNID
        return self._insert("listening", {
            "session_id": session_id, "created_utc": to_db(created_utc), "freq_hz": int(freq_hz),
            "band": band_for(int(freq_hz), self.itu_region).code, **values,
        })

    def update_listening(self, listening_id: int, updated_utc: datetime, **values) -> None:
        """Edit a listening. Never moves it to another session nor touches ``created_utc``."""
        unknown = set(values) - set(LISTENING_FIELDS)
        if unknown:
            raise ValueError(f"unknown listening fields: {unknown}")
        if "station" in values and not str(values["station"]).strip():
            values["station"] = UNID
        if "freq_hz" in values:
            values["band"] = band_for(int(values["freq_hz"]), self.itu_region).code
        values["updated_utc"] = to_db(updated_utc)
        sets = ", ".join(f"{k} = ?" for k in values)
        self.conn.execute(f"UPDATE listening SET {sets} WHERE id = ?", (*values.values(), listening_id))

    def get_listening(self, listening_id: int) -> Listening | None:
        row = self.conn.execute("SELECT * FROM listening WHERE id = ?", (listening_id,)).fetchone()
        return _listening(row) if row else None

    def listenings(self, session_id: int | None = None) -> list[Listening]:
        if session_id is None:
            rows = self.conn.execute("SELECT * FROM listening ORDER BY created_utc, id").fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM listening WHERE session_id = ? ORDER BY created_utc, id", (session_id,)
            ).fetchall()
        return [_listening(r) for r in rows]

    # -- suggestions (IDEA.md §4.7) -------------------------------------------
    def auto_station(self, freq_hz: int, tolerance_hz: int) -> str:
        """Station of the most recent listening within ±tolerance, or ``UNID``."""
        row = self.conn.execute(
            """SELECT station FROM listening WHERE freq_hz BETWEEN ? AND ?
               ORDER BY created_utc DESC, id DESC LIMIT 1""",
            (freq_hz - tolerance_hz, freq_hz + tolerance_hz),
        ).fetchone()
        return row["station"] if row else UNID

    def station_candidates(self, freq_hz: int, tolerance_hz: int, limit: int = 20) -> list[StationCandidate]:
        """Identified stations logged within ±tolerance: closest first, then most recent."""
        rows = self.conn.execute(
            """SELECT station, freq_hz, created_utc, mode, language FROM listening
               WHERE freq_hz BETWEEN ? AND ? AND station <> ?
               ORDER BY created_utc DESC, id DESC""",
            (freq_hz - tolerance_hz, freq_hz + tolerance_hz, UNID),
        ).fetchall()
        best: dict[str, dict] = {}
        for r in rows:  # newest first
            entry = best.get(r["station"])
            dist = abs(r["freq_hz"] - freq_hz)
            if entry is None:
                best[r["station"]] = {"dist": dist, "freq": r["freq_hz"], "last": r["created_utc"],
                                      "mode": r["mode"], "language": r["language"]}
            elif dist < entry["dist"]:
                entry["dist"], entry["freq"] = dist, r["freq_hz"]
        ordered = sorted(best.items(), key=lambda kv: kv[1]["last"], reverse=True)  # newest first…
        ordered.sort(key=lambda kv: kv[1]["dist"])  # …then closest first (stable sort keeps date order)
        return [
            StationCandidate(station=name, freq_hz=e["freq"], last_utc=from_db(e["last"]),
                             mode=e["mode"], language=e["language"])
            for name, e in ordered[:limit]
        ]

    def last_mode_for_band(self, band_code: str) -> str | None:
        row = self.conn.execute(
            """SELECT mode FROM listening WHERE band = ? AND mode <> ''
               ORDER BY created_utc DESC, id DESC LIMIT 1""",
            (band_code,),
        ).fetchone()
        return row["mode"] if row else None

    def languages_by_use(self) -> list[str]:
        rows = self.conn.execute(
            """SELECT language FROM listening WHERE language <> ''
               GROUP BY language ORDER BY COUNT(*) DESC, MAX(created_utc) DESC, language"""
        ).fetchall()
        return [r["language"] for r in rows]

    # -- attachments ----------------------------------------------------------
    def add_attachment(
        self, listening_id: int, kind: str, rel_path: str, created_utc: datetime,
        duration_s: float | None = None, sample_rate: int | None = None,
    ) -> int:
        return self._insert("attachment", {
            "listening_id": listening_id, "kind": kind, "rel_path": rel_path,
            "created_utc": to_db(created_utc), "duration_s": duration_s, "sample_rate": sample_rate,
        })

    def get_attachment(self, attachment_id: int) -> Attachment | None:
        row = self.conn.execute("SELECT * FROM attachment WHERE id = ?", (attachment_id,)).fetchone()
        return _attachment(row) if row else None

    def set_attachment_label(self, attachment_id: int, label: str | None) -> None:
        self.conn.execute("UPDATE attachment SET label = ? WHERE id = ?", (label or None, attachment_id))

    def attachments(self, listening_id: int) -> list[Attachment]:
        rows = self.conn.execute(
            "SELECT * FROM attachment WHERE listening_id = ? ORDER BY created_utc, id", (listening_id,)
        ).fetchall()
        return [_attachment(r) for r in rows]

    def attachment_kinds(self) -> dict[int, set[str]]:
        """For the tree icons: listening id -> {'audio', 'image'}."""
        kinds: dict[int, set[str]] = {}
        for r in self.conn.execute("SELECT DISTINCT listening_id, kind FROM attachment"):
            kinds.setdefault(r["listening_id"], set()).add(r["kind"])
        return kinds

    def names(self, table: str) -> dict[int, str]:
        """id -> name for location, radio or antenna, archived included (for labels and tooltips)."""
        return {r["id"]: r["name"] for r in self.list_items(table, include_archived=True)}

    def set_attachment_path(self, attachment_id: int, rel_path: str) -> None:
        self.conn.execute("UPDATE attachment SET rel_path = ? WHERE id = ?", (rel_path, attachment_id))
        self.conn.commit()

    def heard_between(self, low_hz: int, high_hz: int, since: datetime,
                      session_id: int | None = None) -> list[tuple[int, str, datetime, int]]:
        """(freq_hz, station, created_utc, session_id) of listenings in a frequency range since a
        moment, and all of ``session_id``'s in that range."""
        rows = self.conn.execute(
            "SELECT freq_hz, station, created_utc, session_id FROM listening WHERE freq_hz BETWEEN ? AND ? "
            "AND (created_utc >= ? OR session_id IS ?)",
            (low_hz, high_hz, to_db(since), session_id),
        ).fetchall()
        return [(r[0], r[1], from_db(r[2]), r[3]) for r in rows]

    def old_recordings(self) -> list[Attachment]:
        """Audio attachments still named the old way (``…/L000123_rec1.flac``), oldest first."""
        rows = self.conn.execute(
            """SELECT * FROM attachment WHERE kind = 'audio'
               AND rel_path GLOB '*/L[0-9][0-9][0-9][0-9][0-9][0-9]_rec[0-9]*.flac'
               ORDER BY created_utc, id"""
        ).fetchall()
        return [_attachment(r) for r in rows]

    def recording_paths(self) -> list[str]:
        """Relative paths of every audio attachment (to number recordings per station)."""
        return [r["rel_path"] for r in self.conn.execute("SELECT rel_path FROM attachment WHERE kind = 'audio'")]

    def next_attachment_index(self, listening_id: int, kind: str) -> int:
        """1 + the highest index used so far (``_rec3`` -> 4), so deleted numbers are never reused."""
        tag = ATTACHMENT_TAGS[kind]
        rows = self.conn.execute(
            "SELECT rel_path FROM attachment WHERE listening_id = ? AND kind = ?", (listening_id, kind)
        ).fetchall()
        used = [int(m.group(1)) for r in rows if (m := re.search(rf"_{tag}(\d+)\.[^/]*$", r["rel_path"]))]
        return max(used, default=0) + 1
