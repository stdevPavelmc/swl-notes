# SPDX-License-Identifier: GPL-3.0-or-later
"""Exports (IDEA.md §6) against the examples of the specification, and the .zip backup."""

from __future__ import annotations

import csv
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from swl_notes.db import Store, open_database
from swl_notes.export.adif import ascii_text, to_adi, to_adx
from swl_notes.export.backup import make_backup
from swl_notes.export.bundle import write_zip
from swl_notes.export.csv_export import COLUMNS, CsvOptions, to_csv
from swl_notes.export.data import ALL, BAND, MONTH, RANGE, SESSION, YEAR, Scope, collect
from swl_notes.export.human import HumanOptions, level_text, to_human


def t(d, hm):
    return datetime(2026, 2, d, int(hm[:2]), int(hm[2:]), tzinfo=UTC)


@pytest.fixture
def log(tmp_path):
    conn = open_database(tmp_path / "swl-notes.sqlite")
    store = Store(conn)
    store.update_operator(first_name="Pavel", last_name="Milanes", callsign="co7wt")
    home = store.add_location("Casa", country="Cuba", province="Camagüey", city="Camagüey", grid_locator="FL11")
    ft, pl = store.add_radio("Yaesu FT-991A"), store.add_radio("TECSUN PL-880")
    wire, tele = store.add_antenna("Hilo largo"), store.add_antenna("Telescópica integrada")
    s1 = store.create_session(t(1, "2102"), home, ft, wire)
    add = store.add_listening
    add(s1, t(1, "2113"), 5_010_000, station="WRMI Legends", language="English", mode="AM", radio_id=ft,
        antenna_id=wire, s_avg_db=10, s_min_db=6, s_peak_db=14, s_now_db=9, sinpo="44344", comments="Wavescan program",
        listened_s=720)
    rebelde = add(s1, t(1, "2118"), 5_024_800, station="Radio Rebelde", language="Español", mode="AM", radio_id=pl,
                  antenna_id=tele, s_avg_db=-6, s_min_db=-12, s_peak_db=0, sinpo="34344",
                  comments="Noticiero\nQSB lento")
    add(s1, t(1, "2121"), 5_025_000, station="UNID", mode="AM", radio_id=ft, antenna_id=wire, s_avg_db=-36,
        s_min_db=-36, s_peak_db=-36, comments="sounds like arabic speech")
    add(s1, t(1, "2141"), 9_490_000, station="R. República", language="French", mode="AM", radio_id=ft,
        antenna_id=wire, s_avg_db=20, comments="good signal")
    s2 = store.create_session(t(3, "0010"), home, ft, wire)
    add(s2, t(3, "0025"), 7_110_000, station="Radio Martí", language="Español", mode="LSB", radio_id=ft,
        antenna_id=wire)
    store.add_attachment(rebelde, "audio", "multimedia/2026/02/01/L000002_rec1.flac", t(1, "2119"), 42.0, 24000)
    store.add_attachment(rebelde, "image", "multimedia/2026/02/01/L000002_img1.png", t(1, "2120"), None, None)
    yield store, tmp_path, (s1, s2)
    conn.close()


def test_scopes(log):
    store, _, (s1, s2) = log
    count = lambda scope: len(collect(store, scope).entries)  # noqa: E731
    assert count(Scope()) == 5
    assert count(Scope(YEAR, year=2026)) == 5 and count(Scope(YEAR, year=2025)) == 0
    assert count(Scope(MONTH, year=2026, month=2)) == 5
    assert count(Scope(SESSION, session_id=s1)) == 4
    assert count(Scope(BAND, session_id=s1, band="60m")) == 3
    assert count(Scope(RANGE, first=date(2026, 2, 2), last=date(2026, 2, 3))) == 1
    assert count(Scope(RANGE, first=date(2026, 2, 1), last=date(2026, 2, 1))) == 4
    assert count(Scope(ALL, needle="rebelde")) == 1 and count(Scope(ALL, needle="5024,8")) == 1
    data = collect(store, Scope(SESSION, session_id=s1))
    assert data.summary() == {"listenings": 4, "sessions": 1, "bands": 2, "radios": 2, "antennas": 2}


def test_human_text_matches_the_specification(log):
    store, _, (s1, _) = log
    text = to_human(collect(store, Scope(SESSION, session_id=s1)))
    assert text == (
        "RX session for February 1, 2026 from 2102 UTC, from Camagüey, Cuba\n"
        "\n"
        "Legend for the radios/antennas:\n"
        "\n"
        "* [RA]: Yaesu FT-991A\n"
        "* [RB]: TECSUN PL-880\n"
        "* [AA]: Hilo largo\n"
        "* [AB]: Telescópica integrada\n"
        "\n"
        "60m\n"
        "===\n"
        "5010 - 2113z (12 min) - WRMI Legends, English [RA/AA] S9+10dB SINPO: 44344 Wavescan program\n"
        "5024.8 - 2118z - Radio Rebelde, Español [RB/AB] S7-9 SINPO: 34344 Noticiero / QSB lento\n"
        "5025 - 2121z - UNID [RA/AA] S3 sounds like arabic speech\n"
        "\n"
        "31m\n"
        "===\n"
        "9490 - 2141z - R. República, French [RA/AA] S9+20dB good signal\n"
    )


def test_human_text_single_equipment_spanish_and_options(log):
    store, _, (s1, s2) = log
    text = to_human(collect(store, Scope()), HumanOptions(language="es", nominal=True, attachments=True))
    sessions = text.split("\n\n\n")
    assert len(sessions) == 2
    assert sessions[1].splitlines()[:3] == [
        "Sesión RX del 3 de febrero de 2026 a partir de las 0010 UTC, desde Camagüey, Cuba", "",
        "Radio: Yaesu FT-991A · Antena: Hilo largo"]
    assert "7110 - 0025z - Radio Martí, Español\n" in sessions[1]
    assert ("5025 - 2118z - Radio Rebelde, Español [RB/AB] S7-9 SINPO: 34344 Noticiero / QSB lento "
            "[rec 0:42] [img] (5024.800 kHz)") in sessions[0]


@pytest.mark.parametrize(("city", "country", "ending"), [
    ("", "Cuba", "2102 UTC, from Cuba"), ("Camagüey", " ", "2102 UTC, from Camagüey"), ("", "", "2102 UTC")])
def test_human_text_header_with_an_incomplete_location(log, city, country, ending):
    store, _, (s1, _) = log
    data = collect(store, Scope(SESSION, session_id=s1))
    for e in data.entries:
        e.location.city, e.location.country = city, country
    assert to_human(data).splitlines()[0].endswith(ending)
    for e in data.entries:
        e.location = None
    assert to_human(data).splitlines()[0].endswith("2102 UTC")


def test_level_text_range_rule(log):
    store, _, _ = log
    entries = {e.listening.station: e for e in collect(store, Scope()).entries}
    assert level_text(entries["Radio Rebelde"]) == "S7-9"  # S7…S9, does not pass S9
    assert level_text(entries["WRMI Legends"]) == "S9+10dB"  # peak above S9: just the average
    assert level_text(entries["Radio Martí"]) == ""  # no S-meter


def test_csv(log):
    store, _, _ = log
    text = to_csv(collect(store, Scope()))
    rows = list(csv.reader(io.StringIO(text)))
    assert tuple(rows[0]) == COLUMNS
    rebelde = dict(zip(COLUMNS, rows[2]))
    assert rebelde == {
        "date_utc": "2026-02-01", "time_utc": "21:18", "listened_min": "", "freq_khz": "5024.8", "band": "60m", "mode": "AM",
        "station": "Radio Rebelde", "language": "Español", "sinpo": "34344", "s_avg": "S8", "s_now": "",
        "s_min": "S7", "s_peak": "S9", "location": "Casa", "grid": "FL11", "radio": "TECSUN PL-880",
        "antenna": "Telescópica integrada", "session": "d1 21:02z", "comments": "Noticiero\\ QSB lento",
        "attachments": "L000002_rec1.flac;L000002_img1.png"}
    assert len(text.splitlines()) == len(rows)  # one physical line per row, whatever the comments
    semi = to_csv(collect(store, Scope()), CsvOptions(delimiter=";", bom=True, s_as_db=True))
    assert semi.startswith("﻿date_utc;time_utc;")
    assert ";-6;;-12;0;" in semi
    media_rows = list(csv.reader(io.StringIO(to_csv(collect(store, Scope()), with_media=True))))
    assert dict(zip(COLUMNS, media_rows[2]))["attachments"] == (
        "multimedia/2026/02/01/L000002_rec1.flac;multimedia/2026/02/01/L000002_img1.png")

def test_adi(log):
    store, _, _ = log
    text = to_adi(collect(store, Scope()), datetime(2026, 12, 10, 15, 0, tzinfo=UTC))
    header, records = text.split("<EOH>")
    assert "<ADIF_VER:5>3.1.5" in header and "<PROGRAMID:9>SWL Notes" in header
    assert "<CREATED_TIMESTAMP:15>20261210 150000" in header
    text.encode("ascii")  # pure ASCII
    marti = [r for r in records.split("<EOR>") if "Radio Marti" in r][0]
    assert "<CALL:11>Radio Marti" in marti and "<SWL:1>Y" in marti and "<FREQ:4>7.11" in marti
    assert "<BAND:3>40m" in marti and "<MODE:3>SSB" in marti and "<SUBMODE:3>LSB" in marti
    assert "<STATION_CALLSIGN:5>CO7WT" in marti and "<MY_GRIDSQUARE:4>FL11" in marti
    assert "<MY_CITY:8>Camaguey" in marti and "<APP_SWLNOTES_PROVINCE:8>Camaguey" in marti
    rebelde = [r for r in records.split("<EOR>") if "Rebelde" in r][0]
    assert "<BAND:" not in rebelde  # 60m broadcast is not an ADIF band: not an ADIF band
    assert "<FREQ:6>5.0248" in rebelde and "<RST_RCVD:5>34344" in rebelde
    assert "<COMMENT:21>Noticiero / QSB lento" in rebelde and "<NOTES:20>Noticiero\r\nQSB lento" in rebelde
    assert "<APP_SWLNOTES_S_AVG:2>-6" in rebelde and "<APP_SWLNOTES_LANGUAGE:7>Espanol" in rebelde
    assert ascii_text("Радио") == "?????"


def test_adx_keeps_accents(log):
    store, _, _ = log
    text = to_adx(collect(store, Scope()), datetime(2026, 12, 10, 15, 0, tzinfo=UTC))
    root = ET.fromstring(text.encode("utf-8"))
    assert root.find("HEADER/ADIF_VER").text == "3.1.5"
    records = root.findall("RECORDS/RECORD")
    assert len(records) == 5
    marti = next(r for r in records if r.find("CALL").text == "Radio Marti")
    app = {a.get("FIELDNAME"): a.text for a in marti.findall("APP")}
    assert app["STATION"] == "Radio Martí" and app["LANGUAGE"] == "Español"
    assert marti.find("MY_CITY_INTL").text == "Camagüey" and marti.find("MY_CITY").text == "Camaguey"
    assert marti.find("MY_RIG_INTL") is None  # "Yaesu FT-991A" is already ASCII


def test_zip_with_attachments(log):
    store, root, (s1, _) = log
    media = root / "multimedia/2026/02/01"
    media.mkdir(parents=True)
    (media / "L000002_rec1.flac").write_bytes(b"fLaC")
    data = collect(store, Scope(SESSION, session_id=s1))
    missing = write_zip(root / "out.zip", "swl-notes.csv", to_csv(data, with_media=True), data, root)
    assert missing == ["multimedia/2026/02/01/L000002_img1.png"]
    with zipfile.ZipFile(root / "out.zip") as zf:
        assert sorted(zf.namelist()) == ["multimedia/2026/02/01/L000002_rec1.flac", "swl-notes.csv"]


def test_backup_is_consistent_and_skips_pending(log):
    store, root, _ = log
    (root / "dictionary.txt").write_text("QSB\n")
    (root / "multimedia/.pending").mkdir(parents=True)
    (root / "multimedia/.pending/x.flac").write_bytes(b"x")
    (root / "multimedia/2026/02/01").mkdir(parents=True)
    (root / "multimedia/2026/02/01/L000002_img1.png").write_bytes(b"png")
    target = root / "backup.zip"
    assert make_backup(store.conn, root, target) == 3
    with zipfile.ZipFile(target) as zf:
        names = sorted(zf.namelist())
        assert names == ["dictionary.txt", "multimedia/2026/02/01/L000002_img1.png", "swl-notes.sqlite"]
        zf.extract("swl-notes.sqlite", root / "restored")
    restored = Store(open_database(root / "restored/swl-notes.sqlite"))
    assert len(restored.listenings()) == 5
    restored.conn.close()


# -- dialog ---------------------------------------------------------------------------------
@pytest.fixture
def dialog_env(qapp, log, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Cancel)
    return log


def make_dialog(store, root, scope=None, needle=""):
    from swl_notes.ui.export_dialog import ExportDialog

    d = ExportDialog(store, root, "es", scope, needle=needle,
                     clock=lambda: datetime(2026, 12, 10, 15, 0, tzinfo=UTC))
    d.export_dir = root
    d._sync_format()
    return d


def test_dialog_defaults_preview_and_switching(dialog_env):
    store, root, (s1, s2) = dialog_env
    d = make_dialog(store, root, Scope(SESSION, session_id=s1))
    assert d.r_session.isChecked() and d.format() == "human"
    assert d.session_label.text() == "<b>d1, 21:02z</b>"
    d.refresh()
    assert d.preview.toPlainText().startswith("RX session for February 1, 2026 from 2102 UTC")
    assert "4 listenings" in d.summary.text() and "2 radios" in d.summary.text()
    assert Path(d.dest.text()).name == "swl-notes_2026-02-01_2102z.txt"
    d.format_group.button(1).setChecked(True)  # ADIF
    d.refresh()
    assert Path(d.dest.text()).suffix == ".adi" and "<EOH>" in d.preview.toPlainText()
    d.adx.setChecked(True)
    assert Path(d.dest.text()).suffix == ".adx"
    d.with_media.setChecked(True)
    d.refresh()
    assert Path(d.dest.text()).suffix == ".zip" and "2 attachment files" in d.summary.text()
    d.r_all.setChecked(True)
    d.refresh()
    assert Path(d.dest.text()).name == "swl-notes_all.zip" and "5 listenings" in d.summary.text()
    assert d.human_lang.count() == 2 and d.human_lang.itemData(1) == "es"


def test_dialog_search_filter(dialog_env):
    store, root, _ = dialog_env
    d = make_dialog(store, root, Scope(), needle="Rebelde")
    assert d.only_search.isEnabled()
    d.only_search.setChecked(True)
    d.refresh()
    assert "<b>1 listening</b>" in d.summary.text() and "1 session ·" in d.summary.text()
    assert not make_dialog(store, root).only_search.isEnabled()


def test_dialog_export_writes_and_remembers(dialog_env):
    from swl_notes.ui.export_dialog import SETTING

    store, root, (s1, _) = dialog_env
    d = make_dialog(store, root, Scope(SESSION, session_id=s1))
    d.format_group.button(0).setChecked(True)  # CSV
    d.csv_sep.setCurrentIndex(1)
    out = root / "out" / "mylog.csv"
    d.dest.setText(str(out))
    d._dest_touched = True
    d.export()
    assert d.result.listenings == 4 and out.read_text(encoding="utf-8").startswith("date_utc;time_utc")
    saved = json.loads(store.get_setting(SETTING))
    assert saved["format"] == "csv" and saved["csv_sep"] == ";" and saved["dir"] == str(root / "out")
    again = make_dialog(store, root, Scope(SESSION, session_id=s1))
    assert again.format() == "csv" and again.csv_sep.currentData() == ";"


def test_dialog_adi_is_ascii_and_zip(dialog_env):
    store, root, _ = dialog_env
    d = make_dialog(store, root, Scope())
    d.format_group.button(1).setChecked(True)
    d.dest.setText(str(root / "log.adi"))
    d._dest_touched = True
    d.export()
    (root / "log.adi").read_bytes().decode("ascii")
    d2 = make_dialog(store, root, Scope())
    d2.with_media.setChecked(True)
    d2.dest.setText(str(root / "bundle.zip"))
    d2._dest_touched = True
    d2.export()
    assert len(d2.result.missing) == 2  # the fixture's attachment files do not exist on disk
    with zipfile.ZipFile(root / "bundle.zip") as zf:
        assert zf.namelist() == ["bundle.adi"]


def test_dialog_copy_to_clipboard(dialog_env):
    from PySide6.QtWidgets import QApplication

    store, root, (s1, _) = dialog_env
    d = make_dialog(store, root, Scope(SESSION, session_id=s1))
    d.copy()
    assert QApplication.clipboard().text().startswith("RX session for February 1, 2026")


def test_main_window_export_scope_and_backup(dialog_env, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QMessageBox

    from swl_notes.ui import export_dialog
    from swl_notes.ui.main_window import MainWindow
    from swl_notes.ui.session_tree import LISTENING as T_LISTENING
    from swl_notes.ui.session_tree import NodeKey
    from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING

    store, root, (s1, s2) = dialog_env
    store.set_setting(FIRST_RUN_SETTING, "1")
    w = MainWindow(store, root, "en")
    try:
        assert w.export_action.isEnabled()
        assert w.export_scope(NodeKey(T_LISTENING, listening_id=1)) == Scope(SESSION, session_id=s1)
        assert w.export_scope() == Scope(SESSION, session_id=s2)  # nothing selected: the latest session
        target = root / "elsewhere" / "b.zip"
        target.parent.mkdir()
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(target), ""))
        monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
        assert export_dialog.run_backup(w, store, root, datetime(2026, 12, 10, tzinfo=UTC)) == target
        with zipfile.ZipFile(target) as zf:
            assert "swl-notes.sqlite" in zf.namelist()
        assert store.get_setting("backup_dir") == str(target.parent)
    finally:
        w.shutdown()


@pytest.mark.parametrize(("comments", "expected"), [
    ("Wavescan program", "Wavescan program"),
    ("Noticiero\nQSB lento", "Noticiero\\ QSB lento"),
    ("Weak.\n\nThen R. Rebelde overtook.\n\n\n", "Weak.\\ Then R. Rebelde overtook."),
    ("  first  \r\n   \r\nsecond\n", "first\\ second"),
    ("", ""),
])
def test_csv_comment_on_one_line(comments, expected):
    from swl_notes.export.common import csv_comment

    assert csv_comment(comments) == expected


def test_listened_time_in_exports(log):
    store, _, _ = log
    data = collect(store, Scope())
    rows = list(csv.reader(io.StringIO(to_csv(data))))
    wrmi = dict(zip(COLUMNS, next(r for r in rows if "WRMI Legends" in r)))
    assert wrmi["listened_min"] == "12.0" and wrmi["time_utc"] == "21:13"
    adi = to_adi(data, datetime(2026, 12, 10, 15, 0, tzinfo=UTC))
    record = adi[adi.index("WRMI") - 200: adi.index("WRMI")]
    assert "<TIME_ON:6>210100" in record and "<TIME_OFF:6>211300" in record and "<QSO_DATE_OFF:8>20260201" in record
    rebelde = adi[adi.index("Radio Rebelde") - 200: adi.index("Radio Rebelde")]
    assert "<TIME_ON:6>211800" in rebelde and "TIME_OFF" not in rebelde  # logged before listened time existed
