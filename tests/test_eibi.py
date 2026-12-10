# SPDX-License-Identifier: GPL-3.0-or-later
"""EiBi schedules (IDEA.md §5.5): seasons, reading, matching, download and the Station drop-down."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from swl_notes.eibi import updater
from swl_notes.eibi.codes import parse_readme
from swl_notes.eibi.schedule import ScheduleError, day_matches, on_air, parse, parse_line
from swl_notes.eibi.season import Season, last_sunday, season_for

HEADER = "kHz:75;Time(UTC):93;Days:59;ITU:49;Station:201;Lng:49;Target:62;Remarks:135;P:35;Start:60;Stop:60;"
SAMPLE = "\r\n".join([
    HEADER,
    "5025;0000-2400;irr;CUB;Radio Rebelde;S;Car;q;1;;[1026]",
    "6000;0000-0100;Tu-Fr;CUB;Radio Habana Cuba;S;ENA;q;4;;[0125]",
    "6000;0200-0230;;CUB;Radio Habana Cuba;CR;ENA;q;1;;[0926]",
    "6000;2023-0100;;CHN;China National Radio 1;M;CHN;b;4;;",
    "6000.5;2200-2300;Sa;D;Test Sat;E;Eu;;1;;",
    "5024;2100-2200;;B;Somewhere 1 kHz off;P;SAm;;1;;",
    "5026.5;2100-2200;;B;Too far;P;SAm;;1;;",
    "7000;1200-1300;;XX;Inactive;E;Eu;;8;;",
    "17200;0800-0900;24Dec;S;SAQ Grimeton;-CW;Glo;gr;6;0812;2412",
    "",
]) + "\r\n"


def utc(y, m, d, hh=0, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=UTC)


# -- seasons ---------------------------------------------------------------------------------
def test_seasons():
    assert last_sunday(2026, 3) == date(2026, 3, 29) and last_sunday(2026, 10) == date(2026, 10, 25)
    assert season_for(utc(2026, 12, 10)).code == "B26"
    assert season_for(utc(2027, 1, 5)) == Season(2026, "B")
    assert season_for(utc(2026, 3, 28, 23, 59)).code == "B25"
    assert season_for(utc(2026, 3, 29)).code == "A26"
    assert season_for(utc(2026, 10, 25)).code == "B26"
    b26 = Season(2026, "B")
    assert b26.file_name == "sked-b26.csv" and b26.previous().code == "A26" and b26.next().code == "A27"
    assert b26.start == utc(2026, 10, 25) and b26.end == utc(2027, 3, 28)


# -- reading and matching --------------------------------------------------------------------
def test_parse_line_and_header():
    e = parse_line("5025;0000-2400;irr;CUB;Radio Rebelde;S;Car;q;1;;[1026]")
    assert (e.khz, e.start, e.end, e.station, e.language, e.target, e.last_log) == (
        5025.0, 0, 1440, "Radio Rebelde", "S", "Car", "1026")
    assert e.hours == "0000-2400" and e.stop_date == ""
    assert parse_line("garbage") is None
    with pytest.raises(ScheduleError):
        parse("not;an;eibi;file\n")
    assert len(parse(SAMPLE)) == 9


@pytest.mark.parametrize(("spec", "day", "expected"), [
    ("", utc(2026, 12, 10), True),
    ("Mo-Fr", utc(2026, 12, 10), True),  # Thursday
    ("Mo-Fr", utc(2026, 12, 12), False),
    ("We-Mo", utc(2026, 12, 14), True),  # wraps over the weekend
    ("We-Mo", utc(2026, 12, 15), False),  # Tuesday
    ("Tu,Th", utc(2026, 12, 10), True),
    ("SaSu", utc(2026, 12, 13), True),
    ("1245", utc(2026, 12, 11), True),  # 5 = Friday
    ("1245", utc(2026, 12, 9), False),  # Wednesday
    ("24Dec", utc(2026, 12, 24), True),
    ("24Dec", utc(2026, 12, 25), False),
    ("1.Sa", utc(2026, 12, 5), True),
    ("1.Sa", utc(2026, 12, 12), False),
    ("irr", utc(2026, 12, 10), None),
    ("altFr", utc(2026, 12, 10), None),
    ("Ram", utc(2026, 12, 10), None),
    ("USB", utc(2026, 12, 10), True),
])
def test_days(spec, day, expected):
    assert day_matches(spec, day) is expected


def test_on_air_crossing_midnight_persistence_and_dates():
    schedule = parse(SAMPLE)
    cnr = next(e for e in schedule.entries if e.station.startswith("China"))
    assert on_air(cnr, utc(2026, 12, 10, 23, 0)) and on_air(cnr, utc(2026, 12, 11, 0, 30))
    assert on_air(cnr, utc(2026, 12, 11, 1, 0)) is False
    rhc = next(e for e in schedule.entries if e.days == "Tu-Fr")
    assert on_air(rhc, utc(2026, 12, 11, 0, 30))  # Friday
    assert on_air(rhc, utc(2026, 12, 14, 0, 30)) is False  # Monday
    inactive = next(e for e in schedule.entries if e.station == "Inactive")
    assert on_air(inactive, utc(2026, 12, 10, 12, 30)) is False
    saq = next(e for e in schedule.entries if e.station == "SAQ Grimeton")
    assert on_air(saq, utc(2026, 12, 24, 8, 30)) and on_air(saq, utc(2026, 12, 23, 8, 30)) is False


def test_matches_tolerance_and_order():
    schedule = parse(SAMPLE, "B26")
    found = schedule.matches(5_025_000, utc(2026, 12, 10, 21, 41))
    assert [m.entry.station for m in found] == ["Somewhere 1 kHz off", "Radio Rebelde"]  # certain first
    assert [m.certain for m in found] == [True, False]
    at_2210 = schedule.matches(6_000_000, utc(2026, 12, 12, 22, 10))  # Saturday
    assert [m.entry.station for m in at_2210] == ["China National Radio 1", "Test Sat"]
    assert schedule.matches(6_000_000, utc(2026, 12, 10, 2, 10), tolerance_hz=0)[0].entry.language == "CR"


def test_codes_from_readme():
    readme = "\n".join([
        "D) Codes used.", "   I) Language codes.", "", "   -CW   Morse Station",
        "   CR    Creole / Haitian: Haiti (7m)                                        [hat]",
        "   S     Spanish/Castellano: Spain (30m), Latin America (336m), USA (34m)    [spa]",
        "   AFG   Pashto and Dari (main Afghan languages, see there)", "",
        "   II) Country codes.", "   Countries are referred to by their ITU code", "", "   CUB  Cuba",
        "   III) Target-area codes.", "   Car - Caribbean, Gulf of Mexico, Florida Waters",
        "   IV) Transmitter site codes.", "   CUB: b-Bejucal",
    ])
    codes = parse_readme(readme)
    assert codes.languages == {"-CW": "Morse Station", "CR": "Creole / Haitian", "S": "Spanish/Castellano",
                               "AFG": "Pashto and Dari"}
    assert codes.countries == {"CUB": "Cuba"} and codes.targets == {"Car": "Caribbean, Gulf of Mexico, Florida Waters"}


# -- download ----------------------------------------------------------------------------------
class FakeServer:
    def __init__(self, files):
        self.files = files  # name -> bytes
        self.requests = []

    def __call__(self, url, etag="", last_modified=""):
        name = url.rsplit("/", 1)[1]
        self.requests.append((name, etag))
        if name not in self.files:
            return updater.Response(404)
        body = self.files[name]
        tag = f'"{hash(body)}"'
        if etag == tag:
            return updater.Response(304)
        return updater.Response(200, body, tag, "Sat, 05 Dec 2026 16:49:26 GMT")


def test_update_downloads_once_a_day_and_uses_etag(tmp_path):
    server = FakeServer({"sked-b26.csv": SAMPLE.encode("latin-1"), "README.TXT": b"readme"})
    now = utc(2026, 12, 10, 15)
    result = updater.update(tmp_path, now, server)
    assert result.season.code == "B26" and result.changed and result.checked and not result.error
    assert sorted(result.downloaded) == ["README.TXT", "sked-b26.csv"]
    assert (tmp_path / "eibi/sked-b26.csv").read_bytes() == SAMPLE.encode("latin-1")
    assert updater.last_check(tmp_path) == now
    server.requests.clear()
    assert not updater.update(tmp_path, utc(2026, 12, 10, 20), server).checked and server.requests == []
    again = updater.update(tmp_path, utc(2026, 12, 11, 16), server)  # a day later: conditional requests
    assert again.checked and not again.changed and all(tag for _, tag in server.requests)


def test_update_transition_uses_previous_season(tmp_path):
    server = FakeServer({"sked-b26.csv": SAMPLE.encode("latin-1")})  # A27 not published yet
    result = updater.update(tmp_path, utc(2027, 3, 29, 10), server)
    assert [name for name, _ in server.requests][:2] == ["sked-a27.csv", "sked-b26.csv"]
    assert result.season.code == "B26" and result.downloaded[0] == "sked-b26.csv"
    assert updater.local_season(tmp_path, utc(2027, 4, 1)) == Season(2026, "B")


def test_update_keeps_good_file_on_bad_download_or_no_network(tmp_path):
    server = FakeServer({"sked-b26.csv": SAMPLE.encode("latin-1")})
    updater.update(tmp_path, utc(2026, 12, 10), server)
    server.files["sked-b26.csv"] = b"<html>Service unavailable</html>"
    bad = updater.update(tmp_path, utc(2026, 12, 12), server)
    assert bad.error and (tmp_path / "eibi/sked-b26.csv").read_bytes() == SAMPLE.encode("latin-1")
    offline = updater.update(tmp_path, utc(2026, 12, 14), lambda *a: updater.Response(0, error="no route"),
                             force=True)
    assert offline.error == "no route" and offline.season.code == "B26"
    assert updater.last_check(tmp_path) == utc(2026, 12, 10)  # failures do not count as a check


# -- UI ----------------------------------------------------------------------------------------
@pytest.fixture
def service(qapp, tmp_path):
    from swl_notes.ui.eibi import EibiService

    readme = ("   I) Language codes.\n   CR    Creole / Haitian: Haiti (7m)\n"
              "   II) Country codes.\n   CUB  Cuba\n   III) Target-area codes.\n   Car - Caribbean\n")
    server = FakeServer({"sked-b26.csv": SAMPLE.encode("latin-1"), "README.TXT": readme.encode("latin-1")})
    svc = EibiService(tmp_path, fetch=server)
    svc.start_update(utc(2026, 12, 10), wait=True)
    return svc


def test_items_text(service):
    from PySide6.QtCore import QLocale

    from swl_notes.ui.eibi import eibi_items

    _, matches = service.matches(5_025_000, utc(2026, 12, 10, 21, 41))
    items = eibi_items(matches, service.codes, QLocale("en"))
    assert items[1].text == "Radio Rebelde · Spanish · Car · 0000–2400 · CUB · irregular"
    assert not items[1].certain and items[1].language == "Spanish" and items[1].mode == ""
    assert "Target: Caribbean" in items[1].tooltip and "Last reported: 10/26" in items[1].tooltip
    _, matches = service.matches(6_000_000, utc(2026, 12, 11, 0, 30))
    rhc = next(i for i in eibi_items(matches, service.codes, QLocale("es")) if "Habana" in i.text)
    assert rhc.text == "Radio Habana Cuba · Spanish · ENA · 0000–0100 · Mar–Vie · CUB"
    _, matches = service.matches(6_000_000, utc(2026, 12, 10, 2, 10))
    creole = next(i for i in eibi_items(matches, service.codes) if "Habana" in i.text)
    assert creole.language == "Creole / Haitian"
    _, cw = service.matches(17_200_000, utc(2026, 12, 24, 8, 30))
    assert eibi_items(cw, service.codes)[0].mode == "CW"


def test_station_field_groups_and_choice(qapp, service, tmp_path, monkeypatch):
    from swl_notes.db import Store, open_database
    from swl_notes.domain.sessions import Equipment, SessionService
    from swl_notes.ui.main_window import MainWindow
    from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING

    store = Store(open_database(tmp_path / "db.sqlite"))
    store.set_setting(FIRST_RUN_SETTING, "1")
    SessionService(store).save_new_listening(5_024_800, Equipment(None, None, None, None), utc(2026, 12, 1, 21),
                                             station="R. Rebelde")
    w = MainWindow(store, tmp_path, "en", clock=lambda: utc(2026, 12, 10, 21, 41), eibi=service)
    try:
        w.panel.freq.set_frequency_hz(5_025_000, user=True)
        w._auto_fill(5_025_000)
        field = w.panel.station
        texts = [field.itemText(i) for i in range(field.count())]
        assert texts[0] == "From your log" and texts[1].startswith("R. Rebelde — 5024.8 kHz")
        assert texts[2] == "EiBi B26 · 5025 kHz · 21:41z"
        assert texts[3].startswith("Somewhere 1 kHz off") and texts[4].startswith("Radio Rebelde · Spanish")
        assert not field.model().item(0).isEnabled() and not field.model().item(2).isEnabled()
        assert field.text() == "R. Rebelde" and field.is_auto  # auto-fill is still the log's station
        field.activated.emit(4)
        assert field.value() == "Radio Rebelde" and not field.is_auto
        assert w.panel.language.value() == "Spanish" and w.panel.dirty
        w.panel.dirty = False  # (otherwise a modal "unsaved changes" box would wait for a click)
        w.view_listening(store.listenings()[0].id)  # at the listening's own time (Dec 1, 21:00)
        assert any(field.itemText(i).startswith("EiBi B26 · 5024.8 kHz · 21:00z") for i in range(field.count()))
        w.panel.freq.set_frequency_hz(9_999_000, user=True)
        w.refresh_eibi()
        assert field.eibi_items == []
    finally:
        w.panel.dirty = False
        w.shutdown()


def test_station_popup_opens_on_focus(qapp, monkeypatch):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent

    from swl_notes.ui.eibi import EibiItem
    from swl_notes.ui.fields import StationField

    field = StationField()
    opened = []
    monkeypatch.setattr(field, "showPopup", lambda: opened.append(True))
    field.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    qapp.processEvents()
    assert opened == []  # no EiBi stations: nothing to show
    field.set_eibi([EibiItem("X · E", "", "X", "English", "", True)], "EiBi B26")
    field.set_auto("UNID")
    focused = []
    field.focused.connect(lambda: focused.append(True))
    field.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason))
    qapp.processEvents()
    assert opened == [True] and focused == [True]
    field.set_value("My own text")
    field.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    qapp.processEvents()
    assert opened == [True]  # the user's own text: do not cover it with the list


def test_general_tab_eibi_options(qapp, service, tmp_path):
    from swl_notes.db import Store, open_database
    from swl_notes.ui.settings.dialog import GeneralTab

    store = Store(open_database(tmp_path / "g.sqlite"))
    tab = GeneralTab(tmp_path, ("English",))
    tab.set_eibi(service)
    tab.load(store)
    assert tab.eibi_auto.isChecked() and "B26" in tab.eibi_status.text() and "9 entries" in tab.eibi_status.text()
    tab.eibi_auto.setChecked(False)
    tab.save(store)
    assert store.get_setting("eibi_auto") == "0"
    tab._eibi_done(updater.UpdateResult(Season(2026, "B"), checked=True))
    assert "Already up to date." in tab.eibi_status.text()
