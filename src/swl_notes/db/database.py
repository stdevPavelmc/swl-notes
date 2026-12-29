# SPDX-License-Identifier: GPL-3.0-or-later
"""Open the database and bring its schema up to date (``PRAGMA user_version``)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

# Default antenna names by interface language (IDEA.md §4.10). Only used when the database is created.
DEFAULT_ANTENNAS = {
    "en": ("Built-in telescopic", "Long wire"),
    "es": ("Telescópica integrada", "Hilo largo"),
    "ar": ("تلسكوبي مدمج", "سلك طويل"),
    "bn": ("বিল্ট-ইন টেলিস্কোপিক", "লম্বা তার"),
    "de": ("Eingebaute Teleskopantenne", "Langdraht"),
    "fr": ("Télescopique intégrée", "Long fil"),
    "hi": ("बिल्ट-इन टेलीस्कोपिक", "लॉन्ग वायर"),
    "id": ("Teleskopik bawaan", "Kawat panjang"),
    "it": ("Telescopica integrata", "Filo lungo"),
    "pt": ("Telescópica embutida", "Fio longo"),
    "ru": ("Встроенная телескопическая", "Длинный провод"),
    "ur": ("بلٹ ان ٹیلی اسکوپک", "لمبی تار"),
    "zh": ("内置拉杆天线", "长线天线"),
}

DEFAULT_SETTINGS = {
    "theme": "system",
    "rec_max_seconds": "120",
    "rec_sample_rate": "24000",
    "station_tolerance_khz": "5",
    "session_gap_minutes": "30",
}

SCHEMA_V1 = """
CREATE TABLE operator (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    first_name  TEXT NOT NULL DEFAULT '',
    last_name   TEXT NOT NULL DEFAULT '',
    callsign    TEXT NOT NULL DEFAULT '',
    ui_language TEXT NOT NULL DEFAULT 'en'
);

CREATE TABLE location (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    country      TEXT NOT NULL DEFAULT '',
    province     TEXT NOT NULL DEFAULT '',
    city         TEXT NOT NULL DEFAULT '',
    grid_locator TEXT,
    archived     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE radio (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    has_cat             INTEGER NOT NULL DEFAULT 0,
    cat_backend         TEXT NOT NULL DEFAULT 'managed' CHECK (cat_backend IN ('managed', 'external')),
    hamlib_model        INTEGER,
    serial_port         TEXT,
    baud                INTEGER,
    data_bits           INTEGER,
    stop_bits           INTEGER,
    parity              TEXT,
    handshake           TEXT,
    civ_address         TEXT,
    rigctld_host        TEXT NOT NULL DEFAULT '127.0.0.1',
    rigctld_port        INTEGER NOT NULL DEFAULT 4532,
    poll_freq_ms        INTEGER NOT NULL DEFAULT 250,
    poll_level_ms       INTEGER NOT NULL DEFAULT 250,
    debounce_ms         INTEGER NOT NULL DEFAULT 150,
    timeout_ms          INTEGER NOT NULL DEFAULT 1000,
    retry               INTEGER NOT NULL DEFAULT 2,
    write_delay_ms      INTEGER NOT NULL DEFAULT 0,
    post_write_delay_ms INTEGER NOT NULL DEFAULT 0,
    archived            INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE antenna (
    id       INTEGER PRIMARY KEY,
    name     TEXT NOT NULL,
    notes    TEXT NOT NULL DEFAULT '',
    archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE setting (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE session (
    id          INTEGER PRIMARY KEY,
    started_utc TEXT NOT NULL,
    location_id INTEGER REFERENCES location(id),
    radio_id    INTEGER REFERENCES radio(id),
    antenna_id  INTEGER REFERENCES antenna(id),
    audio_input TEXT,
    forced      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX session_started ON session(started_utc);

CREATE TABLE listening (
    id             INTEGER PRIMARY KEY,
    session_id     INTEGER NOT NULL REFERENCES session(id) ON DELETE CASCADE,
    created_utc    TEXT NOT NULL,
    updated_utc    TEXT,
    freq_hz        INTEGER NOT NULL CHECK (freq_hz > 0),
    band           TEXT NOT NULL,
    mode           TEXT NOT NULL DEFAULT '',
    station        TEXT NOT NULL DEFAULT 'UNID',
    language       TEXT NOT NULL DEFAULT '',
    radio_id       INTEGER REFERENCES radio(id),
    antenna_id     INTEGER REFERENCES antenna(id),
    s_avg_db       REAL,
    s_now_db       REAL,
    s_min_db       REAL,
    s_peak_db      REAL,
    sinpo          TEXT CHECK (sinpo IS NULL OR (length(sinpo) = 5 AND sinpo GLOB '[1-5][1-5][1-5][1-5][1-5]')),
    comments       TEXT NOT NULL DEFAULT '',
    copied_from_id INTEGER REFERENCES listening(id) ON DELETE SET NULL
);
CREATE INDEX listening_freq ON listening(freq_hz);
CREATE INDEX listening_session ON listening(session_id, created_utc);
CREATE INDEX listening_created ON listening(created_utc);

CREATE TABLE attachment (
    id           INTEGER PRIMARY KEY,
    listening_id INTEGER NOT NULL REFERENCES listening(id) ON DELETE CASCADE,
    kind         TEXT NOT NULL CHECK (kind IN ('audio', 'image')),
    rel_path     TEXT NOT NULL UNIQUE,
    created_utc  TEXT NOT NULL,
    duration_s   REAL,
    sample_rate  INTEGER
);
CREATE INDEX attachment_listening ON attachment(listening_id);
"""


def _execute_script(conn: sqlite3.Connection, script: str) -> None:
    # Not executescript(): it would COMMIT the migration's open transaction first.
    for statement in script.split(";"):
        if statement.strip():
            conn.execute(statement)


def _migrate_v1(conn: sqlite3.Connection, language: str) -> None:
    _execute_script(conn, SCHEMA_V1)
    conn.execute("INSERT INTO operator (id, ui_language) VALUES (1, ?)", (language,))
    conn.executemany("INSERT INTO setting (key, value) VALUES (?, ?)", DEFAULT_SETTINGS.items())
    names = DEFAULT_ANTENNAS.get(language, DEFAULT_ANTENNAS["en"])
    conn.executemany("INSERT INTO antenna (name) VALUES (?)", [(n,) for n in names])


def _migrate_v2(conn: sqlite3.Connection, language: str) -> None:
    # ITU region of the listener (IDEA.md §5.2); 'extended' = widest edges of all regions.
    conn.execute(
        "ALTER TABLE operator ADD COLUMN itu_region TEXT NOT NULL DEFAULT 'extended' "
        "CHECK (itu_region IN ('1', '2', '3', 'extended'))"
    )


# Index i holds the step from user_version i to i + 1. Never edit a released step: append a new one.
def _migrate_v3(conn: sqlite3.Connection, language: str) -> None:
    # Display name of an attachment ("Rename" in the attachments list, IDEA.md §4.9). The file
    # keeps its systematic name (L000123_rec1.flac) so the folder stays predictable.
    conn.execute("ALTER TABLE attachment ADD COLUMN label TEXT")


def _migrate_v4(conn: sqlite3.Connection, language: str) -> None:
    # Any file can be attached (kind 'file': PDFs, logs, …). SQLite cannot change a CHECK
    # constraint, so the table is rebuilt with the same columns and ids.
    conn.execute("""
        CREATE TABLE attachment_v4 (
            id           INTEGER PRIMARY KEY,
            listening_id INTEGER NOT NULL REFERENCES listening(id) ON DELETE CASCADE,
            kind         TEXT NOT NULL CHECK (kind IN ('audio', 'image', 'file')),
            rel_path     TEXT NOT NULL UNIQUE,
            created_utc  TEXT NOT NULL,
            duration_s   REAL,
            sample_rate  INTEGER,
            label        TEXT
        )""")
    conn.execute("""INSERT INTO attachment_v4 (id, listening_id, kind, rel_path, created_utc, duration_s,
                                               sample_rate, label)
                    SELECT id, listening_id, kind, rel_path, created_utc, duration_s, sample_rate, label
                    FROM attachment""")
    conn.execute("DROP TABLE attachment")
    conn.execute("ALTER TABLE attachment_v4 RENAME TO attachment")
    conn.execute("CREATE INDEX attachment_listening ON attachment(listening_id)")


def _reband(conn: sqlite3.Connection) -> None:
    """Recompute the band of every listening with the listener's region (the band plan changed)."""
    from swl_notes.domain.bands import DEFAULT_REGION, band_for

    row = conn.execute("SELECT itu_region FROM operator WHERE id = 1").fetchone()
    region = row[0] if row and row[0] else DEFAULT_REGION
    for lid, freq_hz, band in conn.execute("SELECT id, freq_hz, band FROM listening").fetchall():
        new = band_for(freq_hz, region).code
        if new != band:
            conn.execute("UPDATE listening SET band = ? WHERE id = ?", (new, lid))


def _migrate_v5(conn: sqlite3.Connection, language: str) -> None:
    # Up to 50 kHz outside a shortwave broadcast band now counts as that band (9930 kHz → 31m).
    _reband(conn)


def _migrate_v6(conn: sqlite3.Connection, language: str) -> None:
    # The citizens band (CB, 26965–27405 kHz) is a band of its own instead of "26-27MHz".
    _reband(conn)


def _migrate_v7(conn: sqlite3.Connection, language: str) -> None:
    # Listened time: seconds from tuning in to the station until the listening was saved.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(listening)")}
    if "listened_s" not in columns:
        conn.execute("ALTER TABLE listening ADD COLUMN listened_s INTEGER")


def _migrate_v8(conn: sqlite3.Connection, language: str) -> None:
    # GQRX remote control: a client connection ("external") speaking GQRX's own protocol, and the
    # dBFS level that reads as S9 on the meter.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(radio)")}
    if "cat_protocol" not in columns:
        conn.execute("ALTER TABLE radio ADD COLUMN cat_protocol TEXT NOT NULL DEFAULT 'rigctld'")
    if "s9_dbfs" not in columns:
        conn.execute("ALTER TABLE radio ADD COLUMN s9_dbfs REAL NOT NULL DEFAULT -73.0")


def _migrate_v9(conn: sqlite3.Connection, language: str) -> None:
    # Station Book (IDEA.md §4.14): stations' contact data for reception reports. Separate from the
    # station names typed in listenings, which are never changed by it.
    for statement in (
        """CREATE TABLE IF NOT EXISTS station_book (
            id        INTEGER PRIMARY KEY,
            name      TEXT NOT NULL UNIQUE COLLATE NOCASE,
            person    TEXT NOT NULL DEFAULT '',
            emails    TEXT NOT NULL DEFAULT '',   -- "a@x.org, b@y.org"
            address1  TEXT NOT NULL DEFAULT '',
            address2  TEXT NOT NULL DEFAULT '',
            notes     TEXT NOT NULL DEFAULT ''
        )""",
        """CREATE TABLE IF NOT EXISTS station_alias (
            id          INTEGER PRIMARY KEY,
            station_id  INTEGER NOT NULL REFERENCES station_book(id) ON DELETE CASCADE,
            alias       TEXT NOT NULL,
            UNIQUE (station_id, alias)
        )""",
        """CREATE INDEX IF NOT EXISTS station_alias_station ON station_alias(station_id)""",
    ):
        conn.execute(statement)  # not executescript(): it would commit the open transaction


def _migrate_v10(conn: sqlite3.Connection, language: str) -> None:
    # Physical QSL address (Settings → Listener, up to 4 lines) for the paper QSL card asked for in
    # the email reception reports (IDEA.md §4.14).
    columns = {row[1] for row in conn.execute("PRAGMA table_info(operator)")}
    if "qsl_address" not in columns:
        conn.execute("ALTER TABLE operator ADD COLUMN qsl_address TEXT NOT NULL DEFAULT ''")


MIGRATIONS: list[Callable[[sqlite3.Connection, str], None]] = [_migrate_v1, _migrate_v2, _migrate_v3,
                                                               _migrate_v4, _migrate_v5, _migrate_v6,
                                                               _migrate_v7, _migrate_v8, _migrate_v9,
                                                               _migrate_v10]
SCHEMA_VERSION = len(MIGRATIONS)


def migrate(conn: sqlite3.Connection, language: str = "en") -> int:
    """Apply pending migrations, each in its own transaction. Returns the final version."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise RuntimeError(
            f"the database was created by a newer SWL Notes (schema {version}, this version knows {SCHEMA_VERSION})"
        )
    while version < SCHEMA_VERSION:
        with conn:
            conn.execute("BEGIN")
            MIGRATIONS[version](conn, language)
            version += 1
            conn.execute(f"PRAGMA user_version = {version}")
    return version


def open_database(path: str | Path, language: str = "en") -> sqlite3.Connection:
    """Open (creating if needed) and migrate the database at ``path`` (``:memory:`` allowed)."""
    conn = sqlite3.connect(str(path), isolation_level=None)  # explicit transactions only
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, language)
    return conn
