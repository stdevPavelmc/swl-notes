# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 2: bands, formats, data folder, database, sessions, suggestions and deletion."""

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from swl_notes.db import Store, open_database
from swl_notes.db.database import SCHEMA_VERSION, migrate
from swl_notes.domain.bands import (
    AMATEUR,
    BROADCAST,
    CITIZEN,
    EXTENDED,
    REGIONS,
    UTILITY,
    band_by_code,
    band_for,
    bands_for_region,
)
from swl_notes.domain.deletion import DeletionService
from swl_notes.domain.formats import format_khz, from_db, hhmm_z, parse_khz, session_label_parts, to_db
from swl_notes.domain.sessions import Equipment, SessionService
from swl_notes.domain.suggestions import DEFAULT_LANGUAGES, Suggestions
from swl_notes.paths import media_rel_path, resolve_data_dir


def t(text: str) -> datetime:
    """``t("2026-02-01 21:02")`` -> aware UTC datetime."""
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)


@pytest.fixture
def store():
    conn = open_database(":memory:")
    yield Store(conn)
    conn.close()


@pytest.fixture
def svc(store):
    return SessionService(store, clock=lambda: pytest.fail("tests must pass 'now' explicitly"))


EQ = Equipment(location_id=None, radio_id=None, antenna_id=1, audio_input="USB Audio CODEC")


# -- bands ------------------------------------------------------------------------
@pytest.mark.parametrize(
    "khz, code, service",
    [
        (153, "LW", BROADCAST), (670, "MW", BROADCAST), (1700, "MW", BROADCAST),
        (2310, "120m", BROADCAST), (3320, "90m", BROADCAST), (3955, "75m", BROADCAST),
        (5010, "60m", BROADCAST), (5024.8, "60m", BROADCAST), (6000, "49m", BROADCAST),
        (7250, "41m", BROADCAST), (9650, "31m", BROADCAST), (11930, "25m", BROADCAST),
        (13700, "22m", BROADCAST), (15400, "19m", BROADCAST), (17800, "16m", BROADCAST),
        (18950, "15m", BROADCAST), (21600, "13m", BROADCAST), (25800, "11m", BROADCAST),
        (100_100, "FM", BROADCAST),
        (1850, "160m-ham", AMATEUR), (3700, "80m-ham", AMATEUR), (5357, "60m-ham", AMATEUR),
        (7100, "40m-ham", AMATEUR), (10120, "30m-ham", AMATEUR), (14200, "20m-ham", AMATEUR),
        (18100, "17m-ham", AMATEUR), (21200, "15m-ham", AMATEUR), (24950, "12m-ham", AMATEUR),
        (28500, "10m-ham", AMATEUR), (50_125, "6m-ham", AMATEUR), (145_500, "2m-ham", AMATEUR),
        (432_100, "70cm-ham", AMATEUR),
        (4625, "4-5MHz", UTILITY), (8992, "8-9MHz", UTILITY), (500, "0-1MHz", UTILITY),
        (27_185, "CB", CITIZEN), (27_500, "27-28MHz", UTILITY),
    ],
)
def test_band_for(khz, code, service):
    band = band_for(int(round(khz * 1000)))
    assert (band.code, band.service) == (code, service)


def test_broadcast_wins_over_amateur():
    assert band_for(7_250_000).code == "41m"  # inside 40m-ham (Region 2) too
    assert band_for(3_950_000).code == "75m"  # inside 80m-ham too
    assert band_for(7_199_000).code == "40m-ham"


def test_band_labels_and_lookup():
    assert band_for(21_200_000).label == "15m" and band_for(18_950_000).label == "15m"
    assert band_by_code("15m-ham").low_hz == 21_000_000
    assert band_by_code("4-5MHz").service == UTILITY
    with pytest.raises(KeyError):
        band_by_code("nonsense")
    with pytest.raises(ValueError):
        band_for(0)


@pytest.mark.parametrize(
    "khz, region, code",
    [
        (7250, "1", "41m"), (7250, "2", "40m-ham"), (7250, "3", "41m"), (7350, "2", "41m"),
        (7420, "2", "41m"), (7460, "2", "7-8MHz"),
        (3950, "1", "75m"), (3950, "2", "80m-ham"), (3920, "1", "75m"), (3880, "1", "3-4MHz"), (3920, "3", "75m"),
        (153, "1", "LW"), (153, "2", "0-1MHz"), (153, "3", "0-1MHz"),
        (1650, "1", "1-2MHz"), (1650, "2", "MW"), (1650, "3", "1-2MHz"),
        (1805, "1", "1-2MHz"), (1805, "2", "160m-ham"),
        (5357, "1", "60m-ham"), (5335, "1", "5-6MHz"), (5335, "2", "60m-ham"),
        (51_000, "1", "6m-ham"), (53_000, "1", "53-54MHz"), (53_000, "2", "6m-ham"),
        (147_000, "1", "147-148MHz"), (147_000, "2", "2m-ham"),
        (425_000, "2", "70cm-ham"), (425_000, "1", "425-426MHz"),
        (80_000, "3", "FM"), (80_000, "2", "80-81MHz"), (87_700, "1", "FM"), (87_700, "2", "87-88MHz"),
    ],
)
def test_band_depends_on_region(khz, region, code):
    assert band_for(int(khz * 1000), region).code == code


def test_extended_is_the_union_of_regions():
    ext = {b.code: b for b in bands_for_region(EXTENDED)}
    for region in ("1", "2", "3"):
        for band in bands_for_region(region):
            assert ext[band.code].low_hz <= band.low_hz and band.high_hz <= ext[band.code].high_hz
    assert (ext["MW"].low_hz, ext["MW"].high_hz) == (525_000, 1_705_000)
    assert (ext["40m-ham"].low_hz, ext["40m-ham"].high_hz) == (7_000_000, 7_300_000)
    assert "LW" in ext and "75m" in ext  # bands missing in some regions still exist
    with pytest.raises(ValueError):
        bands_for_region("4")
    assert set(REGIONS) == {"1", "2", "3", "extended"}


# -- formats ------------------------------------------------------------------------
@pytest.mark.parametrize("hz, text", [(670_000, "670"), (5_024_800, "5024.8"), (5_024_850, "5024.85"),
                                      (9_999_999, "9999.999"), (100_100_000, "100100")])
def test_format_and_parse_khz(hz, text):
    assert format_khz(hz) == text
    assert parse_khz(text) == hz


def test_parse_khz_accepts_comma_and_rejects_junk():
    assert parse_khz("5024,8") == 5_024_800
    for bad in ("", "abc", "5.0001", "-5", "5..1"):
        with pytest.raises(ValueError):
            parse_khz(bad)


def test_time_formats():
    dt = t("2026-02-01 21:02")
    assert hhmm_z(dt) == "21:02z" and hhmm_z(dt, colon=False) == "2102z"
    assert session_label_parts(dt) == (1, "21:02z")
    assert from_db(to_db(dt)) == dt
    with pytest.raises(ValueError):
        to_db(datetime(2026, 1, 1))  # naive


# -- data folder --------------------------------------------------------------------
def test_resolve_data_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("SWL_NOTES_DIR", raising=False)
    monkeypatch.setattr("swl_notes.system.IS_WINDOWS", False)  # the Windows default: test_system.py
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert resolve_data_dir() == tmp_path / "xdg" / "swl-notes"
    monkeypatch.setenv("SWL_NOTES_DIR", str(tmp_path / "usb"))
    assert resolve_data_dir() == tmp_path / "usb"
    assert resolve_data_dir(str(tmp_path / "cli")) == tmp_path / "cli"


def test_media_rel_path():
    assert media_rel_path(123, t("2026-02-01 21:05"), "audio", 1, ".FLAC") == "multimedia/2026/02/01/L000123_rec1.flac"
    assert media_rel_path(7, t("2026-12-31 23:59"), "image", 2, ".png") == "multimedia/2026/12/31/L000007_img2.png"


# -- database -----------------------------------------------------------------------
def test_new_database_is_seeded(store):
    assert store.conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert [r["name"] for r in store.list_items("antenna")] == ["Built-in telescopic", "Long wire"]
    assert store.get_setting("session_gap_minutes") == "30"
    assert store.get_operator()["ui_language"] == "en"


def test_spanish_seed_and_reopen_is_idempotent(tmp_path):
    path = tmp_path / "log.sqlite"
    conn = open_database(path, "es")
    assert [r["name"] for r in Store(conn).list_items("antenna")] == ["Hilo largo", "Telescópica integrada"]
    conn.close()
    conn = open_database(path, "en")  # already migrated: nothing re-seeded
    assert len(Store(conn).list_items("antenna")) == 2
    conn.close()


def test_newer_schema_is_refused(tmp_path):
    path = tmp_path / "future.sqlite"
    conn = open_database(path)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(RuntimeError, match="newer"):
        migrate(conn)
    conn.close()


def test_constraints(store):
    sid = store.create_session(t("2026-02-01 21:00"))
    with pytest.raises(Exception):
        store.add_listening(sid, t("2026-02-01 21:01"), 5_000_000, sinpo="44364")  # 6 is not valid
    lid = store.add_listening(sid, t("2026-02-01 21:01"), 5_000_000, sinpo="44344", station="  ")
    assert store.get_listening(lid).station == "UNID"
    with pytest.raises(ValueError):
        store.add_listening(sid, t("2026-02-01 21:01"), 5_000_000, band="49m")  # band is computed


def test_archived_items_hidden(store):
    rid = store.add_radio("Yaesu FT-991A", has_cat=1, hamlib_model=1035, baud=38400)
    store.add_radio("TECSUN PL-880")
    store.set_archived("radio", rid)
    assert [r["name"] for r in store.list_items("radio")] == ["TECSUN PL-880"]
    assert len(store.list_items("radio", include_archived=True)) == 2


def test_attachment_index_never_reuses_numbers(store):
    sid = store.create_session(t("2026-02-01 21:00"))
    lid = store.add_listening(sid, t("2026-02-01 21:01"), 5_000_000)
    for i in (1, 2):
        store.add_attachment(lid, "audio", f"multimedia/2026/02/01/L{lid:06d}_rec{i}.flac", t("2026-02-01 21:02"))
    first = store.attachments(lid)[0]
    store.conn.execute("DELETE FROM attachment WHERE id = ?", (first.id,))
    assert store.next_attachment_index(lid, "audio") == 3
    assert store.next_attachment_index(lid, "image") == 1


def test_default_region_is_extended(store):
    assert store.itu_region == EXTENDED
    with pytest.raises(ValueError):
        store.update_operator(itu_region="2")  # only through set_itu_region (recomputes bands)


def test_upgrade_from_schema_v1(tmp_path):
    """A database created before the region existed is upgraded in place and keeps its data."""
    import sqlite3

    from swl_notes.db.database import MIGRATIONS

    path = tmp_path / "v1.sqlite"
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("BEGIN")
    MIGRATIONS[0](conn, "en")
    conn.execute("PRAGMA user_version = 1")
    conn.execute("COMMIT")
    conn.execute("INSERT INTO session (id, started_utc) VALUES (1, '2026-02-01 21:00:00')")
    conn.execute("INSERT INTO listening (session_id, created_utc, freq_hz, band) VALUES (1, '2026-02-01 21:01:00', 7250000, '41m')")
    conn.close()
    conn = open_database(path)
    store = Store(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert store.itu_region == EXTENDED and store.listenings()[0].band == "41m"
    conn.close()


def test_changing_region_recomputes_bands(store):
    sid = store.create_session(t("2026-02-01 21:00"))
    ids = [store.add_listening(sid, t("2026-02-01 21:01"), hz) for hz in (7_250_000, 3_950_000, 9_650_000, 153_000)]
    assert [store.get_listening(i).band for i in ids] == ["41m", "75m", "31m", "LW"]
    assert store.set_itu_region("2") == 3
    assert [store.get_listening(i).band for i in ids] == ["40m-ham", "80m-ham", "31m", "0-1MHz"]
    new = store.add_listening(sid, t("2026-02-01 21:02"), 7_250_000)
    assert store.get_listening(new).band == "40m-ham"  # new listenings use the region too
    assert store.set_itu_region("2") == 0
    with pytest.raises(ValueError):
        store.set_itu_region("Europe")
    assert store.itu_region == "2"


# -- sessions -----------------------------------------------------------------------
def test_first_save_creates_session_then_joins_within_gap(svc, store):
    r1 = svc.save_new_listening(670_000, EQ, now=t("2026-02-01 21:02"), station="Radio Progreso")
    assert r1.new_session
    r2 = svc.save_new_listening(5_024_800, EQ, now=t("2026-02-01 21:32"))  # exactly 30 min: same session
    assert not r2.new_session and r2.session_id == r1.session_id
    r3 = svc.save_new_listening(5_025_000, EQ, now=t("2026-02-01 22:02") + timedelta(seconds=30))
    assert r3.new_session and r3.session_id != r1.session_id  # 30 min 30 s after the last one
    session = store.get_session(r1.session_id)
    assert session.antenna_id == 1 and session.audio_input == "USB Audio CODEC"


def test_session_spans_bands(svc, store):
    a = svc.save_new_listening(670_000, EQ, now=t("2026-02-01 21:02"))
    svc.save_new_listening(5_010_000, EQ, now=t("2026-02-01 21:10"))
    svc.save_new_listening(7_250_000, EQ, now=t("2026-02-01 21:20"))
    assert {lst.band for lst in store.listenings(a.session_id)} == {"MW", "60m", "41m"}
    assert len(store.sessions()) == 1


def test_gap_is_measured_from_last_listening_not_start(svc):
    a = svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 20:00"))
    for minute in (25, 50):  # chain of listenings 25 min apart: 75 min total, one session
        assert svc.save_new_listening(6_000_000, EQ, now=t(f"2026-02-01 20:{minute:02d}")).session_id == a.session_id
    assert svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 21:15")).session_id == a.session_id


def test_midnight_utc_session_stays_on_start_day(svc, store):
    a = svc.save_new_listening(9_650_000, EQ, now=t("2026-12-31 23:50"))
    b = svc.save_new_listening(9_650_000, EQ, now=t("2027-01-01 00:10"))
    assert b.session_id == a.session_id and not b.new_session
    started = store.get_session(a.session_id).started_utc
    assert (started.year, started.month, started.day) == (2026, 12, 31)
    assert session_label_parts(started) == (31, "23:50z")


def test_status_and_closing_soon(svc):
    assert svc.status(t("2026-02-01 21:00")) is None
    svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 21:00"))
    st = svc.status(t("2026-02-01 21:20"))
    assert st.active and not st.closing_soon(t("2026-02-01 21:20"))
    assert st.closing_soon(t("2026-02-01 21:26"))
    assert st.closes_at == t("2026-02-01 21:30")
    assert not svc.status(t("2026-02-01 21:31")).active


def test_configurable_gap(svc, store):
    store.set_setting("session_gap_minutes", "10")
    a = svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 21:00"))
    assert svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 21:11")).session_id != a.session_id


def test_editing_does_not_move_or_reactivate(svc, store):
    old = svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 20:00"), station="UNID")
    svc.edit_listening(old.listening_id, now=t("2026-02-01 22:00"), station="Radio Habana Cuba", freq_hz=6_000_000)
    edited = store.get_listening(old.listening_id)
    assert edited.station == "Radio Habana Cuba" and edited.session_id == old.session_id
    assert edited.created_utc == t("2026-02-01 20:00") and edited.updated_utc == t("2026-02-01 22:00")
    assert svc.active_session(t("2026-02-01 22:00")) is None
    assert svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 22:01")).new_session


def test_edit_recomputes_band(svc, store):
    r = svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 20:00"))
    svc.edit_listening(r.listening_id, now=t("2026-02-01 20:05"), freq_hz=9_650_000)
    assert store.get_listening(r.listening_id).band == "31m"


def test_forced_session(svc, store):
    a = svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 21:00"))
    forced = svc.force_new_session(Equipment(location_id=None, antenna_id=2), now=t("2026-02-01 21:05"))
    r = svc.save_new_listening(6_000_000, EQ, now=t("2026-02-01 21:06"))
    assert r.session_id == forced != a.session_id
    empty = svc.force_new_session(EQ, now=t("2026-02-01 21:10"))
    assert svc.cleanup_on_exit() == 1
    assert store.get_session(empty) is None and store.get_session(forced) is not None


# -- suggestions ----------------------------------------------------------------------
@pytest.fixture
def logged(svc):
    """A small log: Radio Rebelde on 5025 and 5024.8, WRMI on 5010, an UNID on 5026."""
    entries = [
        ("2026-01-10 21:00", 5_025_000, "Radio Rebelde", "AM", "Español"),
        ("2026-01-28 22:00", 5_024_800, "Radio Rebelde", "AM", "Español"),
        ("2026-01-29 03:00", 5_010_000, "WRMI Legends", "AM", "English"),
        ("2026-01-29 04:00", 5_026_000, "UNID", "USB", ""),
        ("2026-02-01 21:00", 6_000_000, "Radio Habana Cuba", "AM", "Español"),
        ("2026-02-01 21:05", 9_650_000, "Voice of Korea", "AM", "Posible inglés"),
    ]
    for when, hz, station, mode, lang in entries:
        svc.save_new_listening(hz, EQ, now=t(when), station=station, mode=mode, language=lang)
    return Suggestions(svc.store)


def test_auto_station_is_most_recent_within_tolerance(logged):
    assert logged.station_for(5_025_000) == "UNID"  # the 5026 UNID is the newest within ±5 kHz
    assert logged.station_for(5_020_000) == "Radio Rebelde"  # 5026 is 6 kHz away; 5024.8 is newest left
    assert logged.station_for(5_006_000) == "WRMI Legends"
    assert logged.station_for(15_000_000) == "UNID"  # nothing nearby


def test_station_candidates_order_and_details(logged, store):
    cands = logged.stations_near(5_024_000)
    assert [c.station for c in cands] == ["Radio Rebelde"]  # WRMI is 14 kHz away; UNID is never listed
    rebelde = cands[0]
    assert rebelde.freq_hz == 5_024_800 and rebelde.last_utc == t("2026-01-28 22:00")
    assert (rebelde.mode, rebelde.language) == ("AM", "Español")
    store.set_setting("station_tolerance_khz", "20")
    assert [c.station for c in logged.stations_near(5_020_000)] == ["Radio Rebelde", "WRMI Legends"]


def test_candidates_same_distance_newest_first(svc, store):
    svc.save_new_listening(7_300_000, EQ, now=t("2026-01-01 10:00"), station="Old")
    svc.save_new_listening(7_310_000, EQ, now=t("2026-01-02 10:00"), station="New")
    assert [c.station for c in Suggestions(store).stations_near(7_305_000)] == ["New", "Old"]


def test_mode_for_band(logged):
    assert logged.mode_for(5_030_000) == "USB"  # last mode used in 60m (the UNID)
    assert logged.mode_for(9_700_000) == "AM"
    assert logged.mode_for(14_200_000) is None


def test_languages_by_use(logged):
    langs = logged.languages(("Español", "Inglés", "Francés"))
    assert langs[:3] == ["Español", "Posible inglés", "English"]  # 3 uses; then newest of the 1-use ones
    assert langs[3:] == ["Inglés", "Francés"]
    defaults = Suggestions(logged.store).languages()
    assert defaults.count("English") == 1 and set(DEFAULT_LANGUAGES) <= set(defaults)


# -- deletion -----------------------------------------------------------------------
@pytest.fixture
def media_log(tmp_path, store, svc):
    """Two sessions in Feb 2026 and one in March, with files on disk."""
    trashed: list[Path] = []

    def fake_trash(path: Path) -> bool:
        trashed.append(path)
        path.unlink()
        return True

    deleter = DeletionService(store, tmp_path, trash=fake_trash)
    ids = {}
    for key, when, hz in [("a1", "2026-02-01 21:02", 670_000), ("a2", "2026-02-01 21:10", 5_010_000),
                          ("a3", "2026-02-01 21:15", 5_024_800), ("b1", "2026-02-03 23:40", 9_650_000),
                          ("c1", "2026-03-05 01:00", 6_000_000)]:
        ids[key] = svc.save_new_listening(hz, EQ, now=t(when))
    for key, kind, n in [("a2", "audio", 1), ("a2", "image", 1), ("a3", "audio", 1), ("b1", "audio", 1)]:
        lid = ids[key].listening_id
        when = store.get_listening(lid).created_utc
        rel = media_rel_path(lid, when, kind, n, ".flac" if kind == "audio" else ".png")
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(b"x")
        store.add_attachment(lid, kind, rel, when)
    return deleter, ids, trashed


def test_delete_band_keeps_rest_of_session(media_log, store):
    deleter, ids, trashed = media_log
    plan = deleter.plan_band(ids["a1"].session_id, "60m")
    assert plan.summary() == {"sessions": 0, "listenings": 2, "recordings": 2, "images": 1, "files": 0}
    result = deleter.execute(plan)
    assert result.not_trashed == [] and len(trashed) == 3
    assert [lst.band for lst in store.listenings(ids["a1"].session_id)] == ["MW"]
    assert store.attachments(ids["a2"].listening_id) == []


def test_deleting_last_listening_removes_session(media_log, store):
    deleter, ids, _ = media_log
    plan = deleter.plan_listening(ids["b1"].listening_id)
    assert plan.summary() == {"sessions": 1, "listenings": 1, "recordings": 1, "images": 0, "files": 0}
    deleter.execute(plan)
    assert store.get_session(ids["b1"].session_id) is None


def test_delete_month_and_year(media_log, store):
    deleter, ids, trashed = media_log
    empty = store.create_session(t("2026-02-20 10:00"))  # a session with no listenings in February
    plan = deleter.plan_month(2026, 2)
    assert plan.summary() == {"sessions": 3, "listenings": 4, "recordings": 3, "images": 1, "files": 0}
    deleter.execute(plan)
    assert [s.id for s in store.sessions()] == [ids["c1"].session_id]
    assert store.get_session(empty) is None
    assert deleter.plan_year(2026).summary() == {"sessions": 1, "listenings": 1, "recordings": 0, "images": 0, "files": 0}
    assert deleter.plan_year(2025).empty


def test_delete_single_attachment(media_log, store, tmp_path):
    deleter, ids, trashed = media_log
    image = [a for a in store.attachments(ids["a2"].listening_id) if a.kind == "image"][0]
    deleter.execute(deleter.plan_attachment(image.id))
    assert [a.kind for a in store.attachments(ids["a2"].listening_id)] == ["audio"]
    assert trashed == [tmp_path / image.rel_path]


def test_trash_failure_is_reported_not_fatal(media_log, store, tmp_path):
    _, ids, _ = media_log
    deleter = DeletionService(store, tmp_path, trash=lambda p: False)
    result = deleter.execute(deleter.plan_listening(ids["a3"].listening_id))
    assert len(result.not_trashed) == 1 and (tmp_path / result.not_trashed[0]).exists()
    assert store.get_listening(ids["a3"].listening_id) is None


def test_missing_files_are_ignored(media_log, store, tmp_path):
    deleter, ids, trashed = media_log
    for a in store.attachments(ids["b1"].listening_id):
        (tmp_path / a.rel_path).unlink()
    assert deleter.execute(deleter.plan_session(ids["b1"].session_id)).not_trashed == []
    assert trashed == []


@pytest.mark.skipif(sys.platform == "win32", reason="freedesktop trash; Windows uses the Recycle Bin")
def test_qt_trash_moves_file(tmp_path, monkeypatch):
    """The real Qt trash, against a temporary XDG data home."""
    pytest.importorskip("PySide6.QtCore")
    from swl_notes.domain.deletion import qt_move_to_trash

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "xdg").mkdir()  # always exists on a real desktop (~/.local/share); Qt does not create it
    f = tmp_path / "rec1.flac"
    f.write_bytes(b"flac")
    assert qt_move_to_trash(f)
    assert not f.exists()
    assert list((tmp_path / "xdg" / "Trash" / "files").iterdir())


@pytest.mark.parametrize(("khz", "code"), [
    (9930, "31m"),  # WTWW, 30 kHz above 31m
    (9950, "31m"), (9950.001, "9-10MHz"),
    (9350, "31m"), (9349.999, "9-10MHz"),
    (5110, "60m"), (5111, "5-6MHz"),
    (4700, "60m"),
    (13560, "22m"),
    (7180, "40m-ham"),  # inside an amateur band: that band wins over a nearby broadcast band
    (1650, "MW"),  # MW, LW and FM keep their edges (1650 is MW in Region 2 / extended anyway)
    (26_150, "11m"), (26_200, "26-27MHz"),
])
def test_out_of_band_broadcasters_go_to_the_nearest_band(khz, code):
    assert band_for(int(round(khz * 1000))).code == code


def test_migration_rebands_out_of_band_listenings(tmp_path):
    import sqlite3

    from swl_notes.db.database import migrate, open_database
    from swl_notes.db.store import Store
    from swl_notes.domain.sessions import Equipment, SessionService

    path = tmp_path / "db.sqlite"
    store = Store(open_database(path))
    lid = SessionService(store).save_new_listening(9_930_000, Equipment(None, None, None, None),
                                                   datetime(2026, 12, 10, 1, tzinfo=UTC), station="WTWW").listening_id
    store.conn.execute("UPDATE listening SET band = '9-10MHz' WHERE id = ?", (lid,))
    store.conn.execute("PRAGMA user_version = 4")
    store.conn.commit()
    store.conn.close()
    conn = sqlite3.connect(path)
    migrate(conn)
    assert conn.execute("SELECT band FROM listening WHERE id = ?", (lid,)).fetchone()[0] == "31m"


def test_band_columns_follow_the_region():
    from swl_notes.domain.bands import band_columns

    broadcast, amateur = band_columns("2")
    assert [c.label for c in broadcast] == ["LW", "MW", "120m", "90m", "75m", "60m", "49m", "41m", "31m", "25m",
                                            "22m", "19m", "16m", "15m", "13m", "11m", "CB", "FM"]
    assert [c.label for c in amateur] == ["160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m"]
    by = {c.label: c for c in broadcast}
    assert not by["LW"].available and not by["75m"].available and by["MW"].available
    assert by["MW"].start_hz == 530_000 and by["41m"].start_hz == 7_300_000 and by["31m"].start_hz == 9_400_000
    assert by["CB"].service == CITIZEN and by["CB"].mode == "AM" and by["FM"].mode == "FM"
    assert by["FM"].start_hz == 88_000_000
    ham = {c.label: c for c in amateur}
    assert [ham[n].mode for n in ("160m", "80m", "60m", "40m", "30m", "20m", "10m")] == [
        "LSB", "LSB", "USB", "LSB", "USB", "USB", "USB"]
    assert ham["40m"].code == "40m-ham" and ham["40m"].high_hz == 7_300_000
    r1 = {c.label: c for c in band_columns("1")[0]}
    assert r1["LW"].available and r1["LW"].start_hz == 153_000 and r1["MW"].start_hz == 531_000
    assert r1["41m"].start_hz == 7_200_000
    assert all(c.available for col in band_columns("extended") for c in col)


def test_merge_sessions_within_one_hour(tmp_path):
    from swl_notes.db import Store, open_database
    from swl_notes.domain.sessions import (
        NEXT,
        NO_NEIGHBOUR,
        OTHER_LOCATION,
        PREVIOUS,
        TOO_FAR,
        Equipment,
        SessionService,
        merge_option,
        merge_sessions,
    )

    store = Store(open_database(tmp_path / "db.sqlite"))
    home, away = store.add_location("Home"), store.add_location("Beach")
    svc = SessionService(store)
    eq = Equipment(home, None, None, None)
    utc = lambda *a: datetime(*a, tzinfo=UTC)  # noqa: E731
    a = svc.save_new_listening(9_930_000, eq, utc(2026, 12, 9, 23, 10)).session_id
    svc.save_new_listening(6_000_000, eq, utc(2026, 12, 9, 23, 25))
    b = svc.save_new_listening(5_025_000, eq, utc(2026, 12, 10, 0, 20)).session_id  # 55 min later, next day
    svc.save_new_listening(5_010_000, eq, utc(2026, 12, 10, 0, 30))
    c = svc.save_new_listening(7_300_000, eq, utc(2026, 12, 10, 1, 45)).session_id  # 75 min after b ends
    d = svc.save_new_listening(9_400_000, Equipment(away, None, None, None), utc(2026, 12, 10, 2, 30)).session_id
    assert len({a, b, c, d}) == 4

    assert merge_option(store, a, PREVIOUS).problem == NO_NEIGHBOUR
    assert merge_option(store, d, NEXT).problem == NO_NEIGHBOUR
    ab = merge_option(store, b, PREVIOUS)
    assert ab.possible and ab.gap == timedelta(minutes=55) and (ab.earlier_id, ab.later_id) == (a, b)
    assert merge_option(store, a, NEXT).possible
    too_far = merge_option(store, b, NEXT)
    assert too_far.problem == TOO_FAR and too_far.gap == timedelta(minutes=75)
    assert merge_option(store, c, NEXT).problem == OTHER_LOCATION
    with pytest.raises(ValueError):
        merge_sessions(store, too_far)

    assert merge_sessions(store, ab) == a
    assert store.get_session(b) is None and store.get_session(a).started_utc == utc(2026, 12, 9, 23, 10)
    assert [lst.freq_hz for lst in store.listenings(a)] == [9_930_000, 6_000_000, 5_025_000, 5_010_000]
    assert store.session_span(a) == (utc(2026, 12, 9, 23, 10), utc(2026, 12, 10, 0, 30), 4)
    assert merge_option(store, c, PREVIOUS).other.id == a  # a is now c's neighbour, still 75 min away
