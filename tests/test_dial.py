"""The band dial (IDEA.md §4.3): names, scale, stations, label layout, widget and window."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from PySide6.QtCore import QPointF, Qt

from swl_notes.domain import dial
from swl_notes.eibi.schedule import is_broadcast, parse_line

NOW = datetime(2026, 12, 11, 1, 0, tzinfo=UTC)


def eibi(line):
    return parse_line(line)


def test_names_get_shorter():
    assert dial.abbreviate("Radio Rumanía Internacional") == "R. Rumanía Int."
    assert dial.abbreviate("Voice of Turkey") == "Vo. Turkey"
    assert dial.abbreviate("WTWW Lebanon, TN") == "WTWW Lebanon"
    assert dial.abbreviate("China Radio International") == "CRI"
    assert dial.initials("Radio Rumanía Internacional") == "RRI"
    assert dial.initials("WRMI Radio Miami Int.") == "WRMI"
    assert dial.fold("R. Rumanía Int.") == ["R. Rumanía", "Int."]
    assert dial.name_forms("Radio Rumanía Internacional") == [
        ["Radio Rumanía Internacional"], ["R. Rumanía Int."], ["R. Rumanía", "Int."], ["RRI"]]
    assert dial.name_forms("WSRF") == [["WSRF"]]


def test_scale_ticks():
    lo, hi = dial.dial_range(5_900_000, 6_200_000)
    assert (lo, hi) == (5_855_000, 6_245_000)
    mw = dial.ticks(*dial.dial_range(530_000, 1_700_000), 1100)
    by_hz = {t.hz: t for t in mw}
    assert by_hz[1_000_000].level == 0 and by_hz[1_000_000].label == "1000"  # MHz: tall
    assert by_hz[900_000].level == 1 and by_hz[900_000].label == "900"  # 100 kHz: labelled
    assert by_hz[950_000].level == 2 and not by_hz[950_000].label  # 50 kHz: short
    sw = {t.hz: t for t in dial.ticks(9_325_000, 9_975_000, 1100)}
    assert sw[9_500_000].label == "9500" and sw[9_550_000].level == 2
    fm = dial.ticks(*dial.dial_range(88_000_000, 108_000_000), 1100)
    assert len(fm) <= dial.MAX_MINOR_TICKS and {t.label for t in fm if t.label} >= {"90", "100"}
    assert dial.snap_step(9_325_000, 9_975_000) == 5_000


def test_broadcast_only_and_shortwave_only():
    assert is_broadcast(eibi("9490;0000-0200;;CUB;Radio Republica;S;CUB;b;1;;"))
    assert not is_broadcast(eibi("9340;0000-2400;;CHN;CNR1 Jammer/Firedrake;;CHN;b;1;;"))
    assert not is_broadcast(eibi("4583;0000-2400;;D;DWD Pinneberg RTTY;-TY;Eu;p;1;;"))
    assert not is_broadcast(eibi("5448;0000-2400;;RUS;E07 Russian Spy Numbers;E;Eu;r;1;;"))
    assert not is_broadcast(eibi("7365;0000-0100;;USA;BBC DIGITAL;E;Eu;w;1;;"))
    assert not is_broadcast(eibi("1180;0000-2400;;USA;Radio Marti;S;CUB;b;1;;"))  # MW: not EiBi's place here


def test_stations_heard_at_this_time():
    heard = [
        (1_180_000, "Radio Marti", NOW - timedelta(days=2, minutes=20)),
        (1_180_000, "Radio Marti", NOW - timedelta(days=1)),  # same frequency: one station
        (1_140_000, "Radio Rebelde", NOW - timedelta(hours=5)),  # another time of day
        (800_000, "Trans World Radio", NOW - timedelta(days=40)),  # too long ago
    ]
    entries = [eibi("1180.0;0000-2400;;USA;Radio Marti;S;CUB;b;1;;"),
               eibi("1580;0000-2400;;USA;WSRF;E;USA;b;1;;")]
    stations = dial.dial_stations(heard, entries, NOW, days=30)
    assert [(s.hz, s.names, s.heard) for s in stations] == [
        (1_180_000, ["Radio Marti"], True), (1_580_000, ["WSRF"], False)]
    assert stations[0].details[0].startswith("Radio Marti · 10/12 01:00z")


def test_session_stations_green_and_older_ones_deduplicated():
    heard = [
        (1_180_000, "Radio Marti", NOW - timedelta(minutes=20), 9),  # this session
        (1_180_000, "Radio Marti", NOW - timedelta(days=1), 8),  # also before: one mark, the session's
        (1_140_000, "Radio Rebelde", NOW - timedelta(days=2, minutes=10), 7),
        (1_140_000, "Radio Rebelde", NOW - timedelta(days=3), 6),  # the same station again: one name
        (1_140_000, "Radio Rebelde", NOW - timedelta(days=5, hours=3), 5),  # another time of day
        (600_000, "Radio Reloj", NOW - timedelta(hours=3), 9),  # the session's, at any time
        (800_000, "Trans World Radio", NOW - timedelta(days=8), 4),  # older than the week
    ]
    stations = dial.dial_stations(heard, [], NOW, session_id=9)  # the default: one week
    assert [(s.hz, s.names, s.in_session) for s in stations] == [
        (600_000, ["Radio Reloj"], True), (1_140_000, ["Radio Rebelde"], False),
        (1_180_000, ["Radio Marti"], True)]
    assert len(stations[1].details) == 1  # deduplicated
    assert dial.DEFAULT_DAYS == 7
    # no active session: nothing is green
    assert not any(s.in_session for s in dial.dial_stations(heard, [], NOW))
    placed = dial.layout(stations, lambda hz: hz / 2_000, lambda t: 6.0 * len(t), 900)
    assert [p.station.in_session for p in placed] == [True, True, False]  # the session's are placed first


def test_layout_never_overlaps_and_logged_stations_go_first():
    stations = [dial.DialStation(9_400_000 + i * 5_000, [f"Radio Station Number {i}"], i == 7) for i in range(30)]

    def x_of(hz):
        return (hz - 9_380_000) / 200_000 * 600

    placed = dial.layout(stations, x_of, lambda t: 6.0 * len(t), 600)
    rows: dict[int, list[tuple[float, float]]] = {}
    for p in placed:
        for k in range(len(p.lines)):
            if p.row >= 0:
                rows.setdefault(p.row + k, []).append((p.x, p.x + p.width))
    for spans in rows.values():
        spans.sort()
        assert all(a[1] + 6 <= b[0] for a, b in zip(spans, spans[1:]))
    first = next(p for p in placed if p.station.heard)
    assert first.lines == ["Radio Station Number 7"] and first.row == 0
    assert any(p.row < 0 for p in placed) and any(len(p.lines) == 1 and len(p.lines[0]) <= 4 for p in placed)


def test_dial_widget_clicks(qapp, monkeypatch):
    from swl_notes.ui.widgets.band_dial import LINE_Y, BandDial

    w = BandDial()
    w.resize(800, 84)
    w.set_band(9_400_000, 9_900_000)
    w.set_stations([dial.DialStation(9_490_000, ["Radio Republica"], True),
                    *[dial.DialStation(9_600_000 + i * 1_000, [f"Crowded Station {i}"], False) for i in range(12)]])
    w.set_tuned(9_490_000)
    w._layout()
    tuned, chosen = [], []
    w.tuneRequested.connect(tuned.append)
    w.stationChosen.connect(lambda hz, name: chosen.append((hz, name)))

    def click(x, y):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QMouseEvent
        pos = QPointF(x, y)
        w.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, pos, w.mapToGlobal(pos),
                                      Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                      Qt.KeyboardModifier.NoModifier))

    rr = next(p for p in w.placements if p.station.hz == 9_490_000)
    click(rr.x + rr.width / 2, w.label_rect(rr).center().y())
    assert chosen == [(9_490_000, "Radio Republica")]
    click(w.x_of(9_701_000), LINE_Y)
    assert tuned == [9_700_000]  # snapped to 5 kHz
    hidden = next(p for p in w.placements if p.row < 0)
    shown = []
    monkeypatch.setattr(w, "open_menu", lambda menu, at: shown.append([a.text() for a in menu.actions()]))
    click(w.x_of(hidden.station.hz), LINE_Y + 4)
    assert shown and any(hidden.station.names[0] in t for t in shown[0])
    w.grab()  # paints without error


def test_window_dial(qapp, tmp_path):
    from swl_notes.db import Store, open_database
    from swl_notes.ui.main_window import MainWindow
    from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING

    store = Store(open_database(tmp_path / "db.sqlite"))
    store.set_setting(FIRST_RUN_SETTING, "1")
    clock = {"t": NOW - timedelta(days=1)}
    w = MainWindow(store, tmp_path, "en", clock=lambda: clock["t"])
    try:
        w.panel.freq.set_frequency_hz(1_180_000, user=True)
        w.panel.station.set_value("Radio Marti")
        assert w.save()
        clock["t"] = NOW
        w.tune_from_dial(1_140_000)
        assert w.panel.freq.frequency_hz() == 1_140_000
        w.refresh_dial()  # the minute tick does it in the app: yesterday's session is no longer active
        assert [(s.names, s.in_session) for s in w.panel.dial.stations] == [(["Radio Marti"], False)]  # cyan
        assert w.panel.dial.tuned_hz == 1_140_000 and w.panel.dial.band[0] <= 1_140_000
        w.panel.station.set_value("Radio Rebelde")
        assert w.save()  # a new session today: its station is green, yesterday's stays cyan
        assert [(s.names, s.in_session) for s in w.panel.dial.stations] == [
            (["Radio Rebelde"], True), (["Radio Marti"], False)]
        store.set_setting(dial.DAYS_SETTING, "0")
        w.refresh_dial()
        assert [s.names for s in w.panel.dial.stations] == [["Radio Rebelde"]]  # the session's always show
    finally:
        w.panel.dirty = False
        w.shutdown()
