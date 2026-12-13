# SPDX-License-Identifier: GPL-3.0-or-later
"""Station Book and email reports (IDEA.md §4.14)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from swl_notes.db import Store, open_database
from swl_notes.db.store import Attachment, Listening, Session
from swl_notes.domain import mail
from swl_notes.domain.station_book import (
    BookStation,
    StationBook,
    StationBookError,
    normalize,
    split_aliases,
    split_emails,
)
from swl_notes.export.data import Entry, Location, Operator
from swl_notes.export.report import report_for
from tests.test_ui import Clock, fill


@pytest.fixture
def book(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    yield StationBook(Store(conn))
    conn.close()


def test_helpers():
    assert normalize("  Voice of Turkey? ") == "voice of turkey"
    assert normalize("Radio Libre {maybe}") == "radio libre"
    assert split_emails("a@x.org, b@y.org;c@z.net  d@w.io") == ["a@x.org", "b@y.org", "c@z.net", "d@w.io"]
    assert split_aliases("RRI\n\nWTWW Lebanon, TN\nRRI") == ["RRI", "WTWW Lebanon, TN"]


def test_crud_and_find(book):
    rri = BookStation(name="Radio Romania International", emails=["eng@rri.ro"], person="QSL editor",
                      address1="60-64 General Berthelot St.", address2="Bucharest, Romania",
                      aliases=["RRI", "Radio Romania Int.", "radio romania international"])
    sid = book.save(rri)
    got = book.get(sid)
    assert got.aliases == ["RRI", "Radio Romania Int."]  # its own name is not an alias
    assert book.find("Radio Romania Int.?").id == sid
    assert book.find("rri").id == sid
    assert book.find("Radio Rebelde") is None
    with pytest.raises(StationBookError):
        book.save(BookStation(name="radio romania INTERNATIONAL"))
    with pytest.raises(StationBookError):
        book.save(BookStation(name="  "))
    got.emails = ["eng@rri.ro", "qsl@rri.ro", "eng@rri.ro"]
    book.save(got)
    assert book.get(sid).emails == ["eng@rri.ro", "qsl@rri.ro"]
    assert BookStation(emails=["ok@x.org", "nope"]).bad_emails() == ["nope"]
    book.delete(sid)
    assert book.stations() == []
    assert book.conn.execute("SELECT COUNT(*) FROM station_alias").fetchone()[0] == 0


def test_merge_keeps_aliases_emails_and_notes(book):
    real = book.save(BookStation(name="WRMI Radio Miami Int.", aliases=["WRMI Miami"]))
    alias = book.save(BookStation(name="WRMI", emails=["info@wrmi.net"], person="Jeff White",
                                  notes="QSLs by email", aliases=["W.R.M.I."]))
    merged = book.merge(alias, real)
    assert [s.name for s in book.stations()] == ["WRMI Radio Miami Int."]
    assert merged.aliases == ["WRMI Miami", "WRMI", "W.R.M.I."]
    assert merged.emails == ["info@wrmi.net"] and merged.person == "Jeff White"
    assert "QSLs by email" in merged.notes
    assert book.find("wrmi").id == real
    with pytest.raises(StationBookError):
        book.merge(real, real)


def test_add_names_skips_known(book):
    book.save(BookStation(name="Voice of Turkey", aliases=["VOT"]))
    assert book.add_names(["Voice of Turkey?", "VOT", "Radio Libre {maybe}", "Radio Libre"]) == 1
    assert [s.name for s in book.stations()] == ["Radio Libre", "Voice of Turkey"]


def test_migration_is_idempotent(tmp_path):
    from swl_notes.db.database import MIGRATIONS
    conn = open_database(tmp_path / "db.sqlite")
    for migration in MIGRATIONS[-2:]:  # v9 and v10 again: nothing breaks
        migration(conn, "en")
    assert conn.execute("SELECT COUNT(*) FROM station_book").fetchone()[0] == 0
    assert conn.execute("SELECT qsl_address FROM operator").fetchone()[0] == ""
    conn.close()


def _entry(tmp_path: Path) -> Entry:
    when = datetime(2026, 12, 10, 21, 13, tzinfo=UTC)
    rec = tmp_path / "rec.flac"
    rec.write_bytes(b"fLaC")
    lst = Listening(id=1, session_id=1, created_utc=when, updated_utc=None, freq_hz=9_610_000, band="31m",
                    mode="AM", station="RRI", language="English", radio_id=1, antenna_id=1, s_avg_db=6.0,
                    s_now_db=None, s_min_db=-6.0, s_peak_db=12.0, sinpo="45444", comments="News, then folk music.",
                    copied_from_id=None, listened_s=720)
    session = Session(id=1, started_utc=when, location_id=1, radio_id=1, antenna_id=1, audio_input=None, forced=False)
    return Entry(lst, session, "31 m", "Broadcast", Location("Home", "Cuba", "Camagüey", "Camagüey", "FL11"),
                 "Malahit DSP2", "Long wire", [Attachment(1, 1, "audio", "rec.flac", when, 2.0, 24000)])


def test_report_text(tmp_path):
    report = report_for(_entry(tmp_path), Operator("Pavel", "Milanes", "co7wt"), tmp_path,
                        to=["eng@rri.ro"], person="Ms. Ioana", station_name="Radio Romania International")
    assert report.to == ["eng@rri.ro"]
    assert report.subject == "Reception report: Radio Romania International, 9610 kHz, 2026-12-10 2113 UTC"
    body = report.body
    assert body.startswith("Dear Ms. Ioana,")
    for text in ("21:01–21:13 UTC (12 min)", "9610 kHz (31 m)", "SINPO:      45444", "S9+6dB average",
                 "Malahit DSP2", "Camagüey, Camagüey, Cuba (grid FL11)", "News, then folk music.",
                 "a recording", "QSL", "Pavel Milanes", "CO7WT"):
        assert text in body, text
    assert report.files == [tmp_path / "rec.flac"]
    assert "postal address" not in body  # no QSL address set: no paragraph


def test_report_includes_the_qsl_address(tmp_path):
    op = Operator("Pavel", "Milanes", "CO7WT", "Pavel Milanes\nCalle 1 #23\n\nCamagüey 70100\nCuba")
    body = report_for(_entry(tmp_path), op, tmp_path).body
    assert ("For a paper QSL card, my postal address is:\n    Pavel Milanes\n    Calle 1 #23\n"
            "    Camagüey 70100\n    Cuba\n") in body
    assert body.index("QSL card or eQSL") < body.index("postal address") < body.index("Best regards")


def test_compose_prefers_xdg_email(tmp_path, monkeypatch):
    monkeypatch.setattr(mail, "SEND_MAPI", None)  # the Linux path, also when the tests run on Windows
    started, opened = [], []
    how = mail.compose(["a@x.org"], "Subj", "Body, ‘quoted’ & 50%", [tmp_path / "r.flac"],
                       start=lambda argv: started.append(argv) or True,
                       open_url=lambda url: opened.append(url) or True, which=lambda _: "/usr/bin/xdg-email")
    assert how == "xdg-email" and not opened
    argv = started[0]
    assert argv[:2] == ["xdg-email", "--utf8"] and argv[-1] == "a@x.org"
    assert argv[argv.index("--attach") + 1] == str((tmp_path / "r.flac").resolve())
    assert argv[argv.index("--body") + 1] == "Body, ‘quoted’ & 50%"
    how = mail.compose([], "S & T", "a\nb", [], start=lambda argv: True, open_url=lambda url: opened.append(url) or True,
                       which=lambda _: None)
    assert how == "mailto" and opened == ["mailto:?subject=S%20%26%20T&body=a%0Ab"]


# -- window -------------------------------------------------------------------------------------
@pytest.fixture
def env(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Cancel)
    from swl_notes.ui.main_window import MainWindow

    conn = open_database(tmp_path / "db.sqlite")
    store = Store(conn)
    loc = store.add_location("Home")
    radio = store.add_radio("Yaesu FT-991A")
    store.set_setting("last_location_id", str(loc))
    store.set_setting("last_radio_id", str(radio))
    window = MainWindow(store, tmp_path, "en", clock=Clock("2026-02-01 21:00"))
    yield window, store
    window.panel.dirty = False
    if window.book_window is not None:
        window.book_window.dirty = False
        window.book_window.close()
    window.close()
    window.shutdown()
    window.deleteLater()
    QApplication.processEvents()
    conn.close()


def test_book_window_crud_merge_and_from_log(env, monkeypatch):
    window, store = env
    fill(window, "9610", station="Radio Romania Int.?")
    assert window.save()
    fill(window, "9510", station="UNID")
    assert window.save()
    book = window.open_station_book()
    assert book.add_from_log() == 1
    assert [s.name for s in book.stations] == ["Radio Romania Int."]

    book.add_station()
    book.name.setText("Radio Romania International")
    book.emails.setText("eng@rri.ro, not-an-email")
    assert "not-an-email" in book.hint.text()
    book.emails.setText("eng@rri.ro")
    assert book.save_current()
    assert [s.name for s in book.stations] == ["Radio Romania Int.", "Radio Romania International"]

    # Merge / Alias: "Radio Romania Int." into the real one
    alias = window.book.find("Radio Romania Int.")
    real = window.book.find("Radio Romania International")
    menus = []
    monkeypatch.setattr(book, "open_menu", lambda menu, at: menus.append([a.text() for a in menu.actions()]))
    book._menu(book.list.visualItemRect(book.item_for(alias.id)).center())
    assert menus == [["Merge / Alias…", "Delete"]]

    def choose(dialog):
        for i in range(dialog.list.count()):
            if dialog.list.item(i).text() == "Radio Romania International":
                dialog.list.setCurrentRow(i)
        return True
    monkeypatch.setattr(book, "run_dialog", choose)
    book.merge(alias)
    assert [s.name for s in book.stations] == ["Radio Romania International"]
    assert window.book.get(real.id).aliases == ["Radio Romania Int."]
    assert book.current.id == real.id
    assert store.listenings()[0].station == "Radio Romania Int.?"  # the log is never changed

    monkeypatch.setattr(book, "ask", lambda text, yes: True)
    book.delete_current()
    assert book.stations == []


def test_email_buttons(env, monkeypatch):
    window, store = env
    area = window.panel.attachments
    assert not area.email_button.isEnabled() and not area.email_station_button.isEnabled()
    fill(window, "9610", station="RRI", comments="Folk music")
    assert window.save()
    assert window.panel.source is None  # blank for the next one, the just-saved one is the email's
    assert area.email_button.isEnabled() and not area.email_station_button.isEnabled()
    assert "not in the Station Book" in area.email_station_button.toolTip()

    window.book.save(BookStation(name="Radio Romania International", emails=["eng@rri.ro"], aliases=["RRI"]))
    window.open_station_book().changed.emit()
    assert area.email_station_button.isEnabled()

    started = []
    monkeypatch.setattr(mail, "SEND_MAPI", None)
    monkeypatch.setattr(mail.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(window, "start_detached", lambda argv: started.append(argv) or True)
    assert window.email_report(to_station=True) == "xdg-email"
    argv = started[-1]
    assert argv[-1] == "eng@rri.ro"
    assert "Radio Romania International" in argv[argv.index("--subject") + 1]
    assert "Folk music" in argv[argv.index("--body") + 1]
    assert window.email_report(to_station=False) == "xdg-email"
    blank = started[-1]
    assert blank[blank.index("--body") + 1] == blank[-1] and "eng@rri.ro" not in blank  # no recipient
