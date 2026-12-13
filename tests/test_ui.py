# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 3: main window — modes, save / edit / delete, tree, search, spelling (offscreen)."""

from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from swl_notes.db import Store, open_database
from swl_notes.domain.formats import parse_khz
from swl_notes.domain.sessions import Equipment, SessionService
from swl_notes.ui import theme
from swl_notes.ui.listening_panel import EDITING, NEW, VIEWING
from swl_notes.ui.session_tree import BAND, LISTENING, SESSION, NodeKey
from swl_notes.ui.spell import SpellChecker


def t(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)


class Clock:
    def __init__(self, start: str) -> None:
        self.now = t(start)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, minutes: float) -> None:
        self.now += timedelta(minutes=minutes)


@pytest.fixture
def env(qapp, tmp_path, monkeypatch):
    # Never block on a dialog: any unexpected modal box answers Cancel.
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Cancel)
    from swl_notes.ui.main_window import MainWindow

    conn = open_database(tmp_path / "db.sqlite")
    store = Store(conn)
    loc = store.add_location("Home")
    radio = store.add_radio("Yaesu FT-991A")
    store.set_setting("last_location_id", str(loc))
    store.set_setting("last_radio_id", str(radio))
    store.set_setting("last_antenna_id", "2")
    clock = Clock("2026-02-01 21:00")
    window = MainWindow(store, tmp_path, "en", clock=clock)
    yield window, store, clock
    window.panel.dirty = False
    window.close()
    window.shutdown()
    window.deleteLater()
    QApplication.processEvents()
    conn.close()


def fill(window, khz: str, station: str = "", sinpo: str = "", comments: str = "", mode: str = "AM") -> None:
    panel = window.panel
    panel.freq.set_frequency_hz(parse_khz(khz), user=True)
    if station:
        panel.station.set_value(station)
    panel.modulation.set_value(mode)
    panel.sinpo.set_value(sinpo or None)
    panel.comments.setPlainText(comments)


def tree_labels(window) -> list[str]:
    return [item.text() for item in window.tree._iter_items()]


# -- new listening ------------------------------------------------------------------
def test_starts_in_new_mode(env):
    window, _, _ = env
    assert window.panel.mode == NEW
    assert "NEW LISTENING" in window.panel.strip.title.text()
    assert not window.panel.strip.edit_button.isEnabled()
    assert window.windowTitle() == "SWL Notes"


def test_save_new_creates_session_and_listening(env):
    window, store, _ = env
    fill(window, "5024.8", "Radio Rebelde", "44343", "Noticiero")
    assert window.panel.dirty
    assert window.save()
    [lst] = store.listenings()
    assert (lst.freq_hz, lst.band, lst.station, lst.sinpo, lst.comments) == (5_024_800, "60m", "Radio Rebelde", "44343", "Noticiero")
    session = store.get_session(lst.session_id)
    assert session.location_id == 1 and session.radio_id == 1 and session.antenna_id == 2
    assert window.statusBar().currentMessage().startswith("Saved · 5024.8 kHz · 60m · New Session d1, 21:00z")
    # Ready for the next one: same frequency and mode, empty data, not dirty.
    panel = window.panel
    assert panel.mode == NEW and not panel.dirty
    assert panel.freq.frequency_hz() == 5_024_800 and panel.modulation.value() == "AM"
    assert panel.comments.toPlainText() == "" and panel.sinpo.value() is None
    assert "Session d1, 21:00z   · active" in tree_labels(window)
    assert "5024.8 - Radio Rebelde" in tree_labels(window)


def test_second_save_joins_session(env):
    window, store, clock = env
    fill(window, "670", "Radio Progreso")
    window.save()
    clock.advance(10)
    fill(window, "5010", "WRMI")
    window.save()
    assert len(store.sessions()) == 1 and len(store.listenings()) == 2
    assert window.statusBar().currentMessage() == "Saved · 5010 kHz · 60m"


def test_empty_station_is_unid_and_validation(env):
    window, store, _ = env
    assert not window.save()  # no frequency
    assert "frequency" in window.statusBar().currentMessage()
    fill(window, "6000", sinpo="")
    window.panel.sinpo.boxes[0].setText("4")  # incomplete SINPO
    assert not window.save()
    assert "SINPO" in window.statusBar().currentMessage()
    window.panel.sinpo.set_value(None)
    assert window.save()
    assert store.listenings()[0].station == "UNID"


def test_auto_fill_station_and_mode(env):
    window, store, clock = env
    fill(window, "5024.8", "Radio Rebelde", mode="USB")
    window.panel.language.set_value("Español")
    window.save()
    clock.advance(5)
    window.panel.modulation.set_value("")
    window.panel.modulation.touched = False
    fill(window, "5026", mode="")
    window._auto_fill(5_026_000)
    station = window.panel.station
    assert station.is_auto and station.text() == "Radio Rebelde"
    assert station.lineEdit().font().italic()
    assert window.panel.modulation.value() == "USB"  # last mode used in the band
    assert "1 previous within ±5 kHz" in window.panel.station_hint.text()
    # Picking the candidate also suggests its language.
    station.activated.emit(0)
    assert not station.is_auto and window.panel.language.value() == "Español"
    window._auto_fill(15_000_000)
    assert station.text() == "Radio Rebelde"  # the user confirmed it: never overwritten


def test_auto_fill_unid_when_nothing_near(env):
    window, _, _ = env
    fill(window, "9999")
    window._auto_fill(9_999_000)
    assert window.panel.station.text() == "UNID" and window.panel.station.is_auto
    assert "none within" in window.panel.station_hint.text()


# -- viewing and editing -----------------------------------------------------------
@pytest.fixture
def saved(env):
    window, store, clock = env
    fill(window, "5024.8", "Radio Rebelde", "44343", "Noticiero")
    window.save()
    clock.advance(40)  # the session is no longer active
    return window, store, clock, store.listenings()[0]


def test_view_then_save_copies_into_new_session(saved, monkeypatch):
    window, store, clock, original = saved
    assert window.view_listening(original.id)
    panel = window.panel
    assert panel.mode == VIEWING and "VIEWING" in panel.strip.title.text()
    assert not panel.location.isEnabled() and not panel.radio.isEnabled()
    assert panel.station.text() == "Radio Rebelde" and panel.sinpo.value() == "44343"
    asked = []
    monkeypatch.setattr(window, "ask_reuse_comment", lambda: asked.append(1) or True)
    assert window.save()
    assert asked == [1]  # comments unchanged -> asked
    new = store.listenings()[-1]
    assert new.id != original.id and new.copied_from_id == original.id
    assert new.session_id != original.session_id  # 40 min later: new session
    assert new.created_utc == clock.now and new.comments == "Noticiero"


def test_view_save_declined_reuse_keeps_panel(saved, monkeypatch):
    window, store, _, original = saved
    window.view_listening(original.id)
    monkeypatch.setattr(window, "ask_reuse_comment", lambda: False)
    assert not window.save()
    assert len(store.listenings()) == 1 and window.panel.mode == VIEWING


def test_edit_updates_in_place(saved):
    window, store, clock, original = saved
    window.view_listening(original.id)
    window.edit_loaded()
    panel = window.panel
    assert panel.mode == EDITING and "EDITING" in panel.strip.title.text()
    assert panel.radio.isEnabled() and not panel.location.isEnabled()
    panel.station.set_value("Radio Habana Cuba")
    panel.comments.setPlainText("Corrected")
    assert window.save()
    [lst] = store.listenings()
    assert lst.id == original.id and lst.station == "Radio Habana Cuba" and lst.comments == "Corrected"
    assert lst.session_id == original.session_id and lst.updated_utc == clock.now
    assert panel.mode == VIEWING
    assert window.sessions.active_session(clock.now) is None  # editing does not reactivate


def test_escape_cancels_edit(saved):
    window, store, _, original = saved
    window.view_listening(original.id)
    window.edit_loaded()
    window.panel.station.set_value("Something else")
    window.panel.dirty = True
    window.discard()
    assert window.panel.mode == VIEWING and window.panel.station.text() == "Radio Rebelde"
    assert store.listenings()[0].station == "Radio Rebelde"


def test_unsaved_changes_guard(saved, monkeypatch):
    window, store, _, original = saved
    fill(window, "6000", "Typing something")
    window.panel.dirty = True
    # Cancel (the env default) keeps the panel as it was.
    assert not window.view_listening(original.id)
    assert window.panel.mode == NEW and window.panel.station.text() == "Typing something"
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Discard)
    assert window.view_listening(original.id)
    assert window.panel.mode == VIEWING and len(store.listenings()) == 1
    window.edit_loaded()
    window.panel.comments.setPlainText("changed")
    window.panel.dirty = True
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Save)
    assert window.confirm_leave()
    assert store.get_listening(original.id).comments == "changed"


# -- sessions, tree and deletion ----------------------------------------------------
def test_force_new_session(env):
    window, store, clock = env
    fill(window, "670", "A")
    window.save()
    clock.advance(2)
    window.force_new_session()
    assert len(store.sessions()) == 2
    assert window.statusBar().currentMessage() == "New Session d1, 21:02z"
    fill(window, "800", "B")
    window.save()
    assert store.listenings()[-1].session_id == store.sessions()[-1].id


def test_tree_structure_order_and_tooltips(env):
    window, store, clock = env
    for khz, station in (("5010", "WRMI"), ("670", "Radio Progreso"), ("9650", "VOK"), ("800", "TWN")):
        fill(window, khz, station)
        window.save()
        clock.advance(1)
    labels = tree_labels(window)
    assert labels[:3] == ["2026", "February", "Session d1, 21:00z   · active"]
    assert labels[3:] == ["MW", "670 - Radio Progreso", "800 - TWN", "60m", "5010 - WRMI", "31m", "9650 - VOK"]
    tip = next(i.toolTip() for i in window.tree._iter_items() if i.text().startswith("Session"))
    assert "Location: Home" in tip and "Radio: Yaesu FT-991A" in tip and "4 listening(s)" in tip


def test_tree_month_names_follow_language(qapp, tmp_path):
    from swl_notes.ui.session_tree import SessionTree

    store = Store(open_database(":memory:"))
    SessionService(store).save_new_listening(6_000_000, Equipment(), now=t("2026-01-05 10:00"))
    tree = SessionTree(store, "es")
    tree.reload()
    assert [i.text() for i in tree._iter_items()][:2] == ["2026", "Enero"]


def test_tree_search(env):
    window, _, clock = env
    for khz, station in (("5010", "WRMI Legends"), ("670", "Radio Progreso"), ("5024.8", "Radio Rebelde")):
        fill(window, khz, station)
        window.save()
        clock.advance(1)
    tree = window.tree

    def visible_leaves():
        out = []

        def walk(parent):
            for r in range(tree.proxy.rowCount(parent)):
                idx = tree.proxy.index(r, 0, parent)
                if tree.proxy.rowCount(idx) == 0:
                    out.append(idx.data())
                walk(idx)
        walk(tree.proxy.index(-1, -1))
        return out

    tree.search.setText("radio")
    assert sorted(visible_leaves()) == ["5024.8 - Radio Rebelde", "670 - Radio Progreso"]
    tree.search.setText("5024,8")
    assert visible_leaves() == ["5024.8 - Radio Rebelde"]
    tree.search.setText("")
    assert len(visible_leaves()) == 3


def test_tree_expansion_is_remembered(env, qapp, tmp_path):
    window, store, _ = env
    fill(window, "670", "A")
    window.save()
    keys = window.tree.expanded_keys()
    assert {"y2026", "m2026-02", "s1", "b1:MW"} <= keys
    window.save_state()
    from swl_notes.ui.main_window import MainWindow

    other = MainWindow(store, tmp_path, "en", clock=window.clock)
    assert window.tree.expanded_keys() <= other.tree.expanded_keys() | {"b1:MW"}
    assert store.get_setting("window_geometry")
    other.close()
    other.shutdown()


def test_delete_band_and_listening(env, monkeypatch):
    window, store, clock = env
    for khz in ("670", "800", "5010"):
        fill(window, khz, "X" + khz)
        window.save()
        clock.advance(1)
    sid = store.sessions()[0].id
    plan = window.plan_for(NodeKey(BAND, 2026, 2, sid, "MW"))
    assert window.describe_plan(plan) == "2 listenings"
    monkeypatch.setattr(window, "confirm_delete", lambda plan: True)
    window.delete_node(NodeKey(BAND, 2026, 2, sid, "MW"))
    assert [lst.freq_hz for lst in store.listenings()] == [5_010_000]
    assert window.statusBar().currentMessage() == "Deleted 2 listenings."
    last = store.listenings()[0]
    window.view_listening(last.id)
    window.delete_node(NodeKey(LISTENING, 2026, 2, sid, "60m", last.id))
    assert store.sessions() == [] and window.panel.mode == NEW
    assert window.describe_plan(window.plan_for(NodeKey(SESSION, 2026, 2, 999))) == ""


def test_delete_cancel_by_default(env):
    window, store, _ = env
    fill(window, "670", "A")
    window.save()
    window.delete_node(NodeKey(LISTENING, 2026, 2, 1, "MW", 1))  # dialog answers Cancel
    assert len(store.listenings()) == 1


def test_describe_plan_plurals(env):
    from swl_notes.domain.deletion import DeletionPlan

    window, _, _ = env
    plan = DeletionPlan(session_ids=[1], listening_ids=[1, 2], recordings=["a"], images=["b", "c"])
    assert window.describe_plan(plan) == "1 session, 2 listenings, 1 recording, 2 images"


def test_equipment_is_remembered(env):
    window, store, _ = env
    window.panel.antenna.set_current_id(1)
    window.panel.equipmentChanged.emit()
    assert store.get_setting("last_antenna_id") == "1"
    fill(window, "6000", "A")
    window.save()
    assert store.listenings()[0].antenna_id == 1


# -- spelling and theme ---------------------------------------------------------------
def test_spell_checker_two_languages_and_personal_words(tmp_path):
    checker = SpellChecker(tmp_path / "dictionary.txt")
    if not checker.available or not any(lang.startswith("es") for lang in checker.languages):
        pytest.skip("no Spanish dictionary installed (Windows: docs/windows-roadmap.md, M3)")
    assert any(lang.startswith("en") for lang in checker.languages)
    for word in ("fading", "portadora", "noticiero", "signal", "UNID", "QSB", "S9"):
        assert checker.check(word), word
    assert not checker.check("Frecuenzia")
    checker.add("Frecuenzia")
    assert SpellChecker(tmp_path / "dictionary.txt").check("Frecuenzia")  # persisted in the data folder


def test_comments_misspellings(env):
    window, _, _ = env
    if not window.checker.available or not any(lang.startswith("es") for lang in window.checker.languages):
        pytest.skip("no Spanish dictionary installed (Windows: docs/windows-roadmap.md, M3)")
    window.panel.comments.setPlainText("Buena señal, good signal, xqzzt")
    assert window.panel.comments.misspelled_words() == ["xqzzt"]


def test_ctrl_enter_in_comments_saves(env):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    window, store, _ = env
    fill(window, "6000", "A")
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    window.panel.comments.keyPressEvent(event)
    assert len(store.listenings()) == 1


def test_theme_switch(env):
    window, _, _ = env
    window.show()  # Qt only notifies visible windows of palette changes
    try:
        theme.apply_theme(theme.THEME_DARK)
        assert theme.is_dark() and theme.current_theme() == "dark"
        window._refresh_strip()
        assert theme.strip_colors("new").background in window.panel.strip.styleSheet()
        theme.apply_theme(theme.THEME_LIGHT)
        QApplication.processEvents()
        assert not theme.is_dark()
        assert theme.strip_colors("new").background in window.panel.strip.styleSheet()  # refreshed live
    finally:
        theme.apply_theme(theme.THEME_SYSTEM)


def test_about(qapp, tmp_path):
    from swl_notes import __version__
    from swl_notes.db import Store, open_database
    from swl_notes.ui.main_window import MainWindow
    from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING

    store = Store(open_database(tmp_path / "db.sqlite"))
    store.set_setting(FIRST_RUN_SETTING, "1")
    w = MainWindow(store, tmp_path, "en")
    try:
        text = w.about_text()
        assert f"SWL Notes {__version__}" in text and str(tmp_path) in text and "EiBi" in text
        assert "Pavel Milanes, CO7WT" in text and "AUTHORS.md" in text  # the author and the contributors
        assert 'href="https://github.com/stdevPavelmc/swl-notes/wiki"' in text  # help on the wiki
        assert w.about_action.shortcut().toString() == "F1"
    finally:
        w.shutdown()


def test_merge_sessions_from_the_tree(qapp, tmp_path, monkeypatch):
    from datetime import UTC, datetime

    from PySide6.QtWidgets import QMessageBox

    from swl_notes.db import Store, open_database
    from swl_notes.domain.sessions import Equipment, SessionService
    from swl_notes.ui.main_window import MainWindow
    from swl_notes.ui.session_tree import SESSION, NodeKey
    from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING

    shown, answer = [], {"button": None}
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box.text()) or 0)
    monkeypatch.setattr(QMessageBox, "clickedButton", lambda box: next(
        (b for b in box.buttons() if b.text() == answer["button"]), None))
    store = Store(open_database(tmp_path / "db.sqlite"))
    store.set_setting(FIRST_RUN_SETTING, "1")
    svc, eq = SessionService(store), Equipment(None, None, None, None)
    a = svc.save_new_listening(9_930_000, eq, datetime(2026, 12, 9, 23, 30, tzinfo=UTC)).session_id
    second = svc.save_new_listening(5_025_000, eq, datetime(2026, 12, 10, 0, 20, tzinfo=UTC))
    w = MainWindow(store, tmp_path, "en", clock=lambda: datetime(2026, 12, 10, 3, 0, tzinfo=UTC))
    try:
        w.view_listening(second.listening_id)
        first_acts = {act.text(): act for act in w.tree.actions_for(NodeKey(SESSION, 2026, 12, a))}
        assert not first_acts["Merge with previous session"].isEnabled()
        acts = {act.text(): act for act in w.tree.actions_for(NodeKey(SESSION, 2026, 12, second.session_id))}
        merge_act = acts["Merge with previous session — 50 min apart"]
        assert merge_act.isEnabled() and not acts["Merge with next session"].isEnabled()
        merge_act.trigger()  # asks; cancelled
        assert "Session d10, 00:20z (1 listening) into Session d9, 23:30z (1 listening)?" in shown[-1]
        assert store.get_session(second.session_id) is not None
        answer["button"] = "Merge"
        merge_act.trigger()
        assert store.get_session(second.session_id) is None and len(store.listenings(a)) == 2
        assert w.panel.source.session_id == a
        assert w.tree.current_key() == NodeKey(SESSION, 2026, 12, a)
        assert merge_act.shortcut().toString() == "Ctrl+Shift+Up"
        w.tree._merge_current("next")  # nothing after it: no request, no dialog
        assert len(shown) == 2
    finally:
        w.panel.dirty = False
        w.shutdown()


def test_saving_drops_trailing_blank_lines_of_comments(qapp, tmp_path):
    from swl_notes.db import Store, open_database
    from swl_notes.ui.main_window import MainWindow
    from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING

    store = Store(open_database(tmp_path / "db.sqlite"))
    store.set_setting(FIRST_RUN_SETTING, "1")
    w = MainWindow(store, tmp_path, "en")
    try:
        w.panel.freq.set_frequency_hz(5_025_000, user=True)
        w.panel.comments.setPlainText("Weak.\n\nThen stronger.\n\n\n  \n")
        assert w.save()
        lst = store.listenings()[0]
        assert lst.comments == "Weak.\n\nThen stronger."
        w.edit_listening(lst.id)
        w.panel.comments.setPlainText("Edited.\n\n")
        assert w.save()
        assert store.get_listening(lst.id).comments == "Edited."
        assert w.panel.comments.toPlainText() == "Edited."  # shown as saved
    finally:
        w.panel.dirty = False
        w.shutdown()


def test_listened_time_from_tune_in_to_save(qapp, tmp_path):
    from datetime import UTC, datetime, timedelta

    from swl_notes.db import Store, open_database
    from swl_notes.ui.main_window import MainWindow
    from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING

    store = Store(open_database(tmp_path / "db.sqlite"))
    store.set_setting(FIRST_RUN_SETTING, "1")
    now = {"t": datetime(2026, 12, 10, 21, 0, tzinfo=UTC)}
    w = MainWindow(store, tmp_path, "en", clock=lambda: now["t"])

    def later(seconds):
        now["t"] += timedelta(seconds=seconds)
        w._tick_clock()

    try:
        w.panel.freq.set_frequency_hz(5_025_000, user=True)  # tune in
        later(300)
        w.panel.freq.set_frequency_hz(5_024_800, user=True)  # fine tuning: keeps counting
        later(150)
        assert w.panel.listened.text() == "Listened 07:30"
        assert w.save()
        first = store.listenings()[0]
        assert first.listened_s == 450
        later(60)  # still there: the next listening counts from the last save
        w.panel.freq.set_frequency_hz(9_930_000, user=True)  # a new station: starts again
        later(40)
        assert w.save()
        assert store.listenings()[-1].listened_s == 40
        w.view_listening(first.id)
        assert w.panel.listened.text() == "Listened 8 min" and not w.panel.listened.isEnabled()
        w.edit_listening(first.id)
        later(600)
        w.panel.comments.setPlainText("edited")
        assert w.save()
        assert store.get_listening(first.id).listened_s == 450  # editing keeps the stored time
    finally:
        w.panel.dirty = False
        w.shutdown()
