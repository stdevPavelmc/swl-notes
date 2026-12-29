# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 4: LED frequency display and S-meter."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent, QWheelEvent

from swl_notes.domain.smeter import SMeterStats, suggested_sinpo_s
from swl_notes.ui.widgets.frequency_display import DIGITS, MAX_HZ, FrequencyDisplay, step_value
from swl_notes.ui.widgets.smeter import SMeter, scale_x


# -- carry and borrow -----------------------------------------------------------------
@pytest.mark.parametrize(
    "value, power, delta, expected",
    [
        (5_024_999, 0, 1, 5_025_000),  # 9 + 1 -> 0, carry through three digits
        (5_025_000, 0, -1, 5_024_999),  # 0 - 1 -> 9, borrow through three digits
        (9_999_999, 3, 1, 10_000_999),  # carry into a new leading digit
        (10_000_000, 6, -1, 9_000_000),
        (5_024_800, 2, 3, 5_025_100),
        (5_024_800, 5, -1, 4_924_800),
        (0, 0, -1, 0),  # clamped at 0 Hz
        (500, 3, -1, 0),
        (MAX_HZ, 0, 1, MAX_HZ),  # clamped at the display maximum
        (9_000_000_000, 9, 1, MAX_HZ),
    ],
)
def test_step_value_carry_borrow_and_limits(value, power, delta, expected):
    assert step_value(value, power, delta) == expected


def test_custom_range(qapp):
    d = FrequencyDisplay()
    d.set_range(100_000, 30_000_000)  # e.g. a receiver's range reported by hamlib
    d.set_frequency_hz(50)
    assert d.frequency_hz() == 100_000
    d.set_frequency_hz(29_999_000)
    d.step(DIGITS - 7, 1)  # +1 MHz
    assert d.frequency_hz() == 30_000_000


# -- mouse ----------------------------------------------------------------------------
@pytest.fixture
def display(qapp):
    d = FrequencyDisplay()
    d.resize(640, 72)
    d.set_frequency_hz(5_024_800)
    changes = []
    d.edited.connect(changes.append)
    d.changes = changes
    return d


def press(d, pos: QPointF, kind=QEvent.Type.MouseButtonPress):
    event = QMouseEvent(kind, pos, d.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    (d.mouseDoubleClickEvent if kind == QEvent.Type.MouseButtonDblClick else d.mousePressEvent)(event)


def digit_point(d, position: int, upper: bool) -> QPointF:
    r = d.digit_rect(position)
    return QPointF(r.center().x(), r.top() + r.height() * (0.25 if upper else 0.75))


def test_hit_maps_every_digit(display):
    for i in range(DIGITS):
        assert display.hit(digit_point(display, i, True)) == (i, True)
        assert display.hit(digit_point(display, i, False)) == (i, False)
    assert display.hit(QPointF(1, 1)) is None


def test_click_upper_and_lower_half(display):
    press(display, digit_point(display, 6, True))  # the 1 kHz digit
    assert display.frequency_hz() == 5_025_800
    press(display, digit_point(display, 9, False))  # the 1 Hz digit: borrow
    assert display.frequency_hz() == 5_025_799
    assert display.changes == [5_025_800, 5_025_799]
    assert display.cursor_pos == 9


def test_double_click_undoes_first_click_and_opens_entry(display):
    press(display, digit_point(display, 6, True))
    press(display, digit_point(display, 6, True), QEvent.Type.MouseButtonDblClick)
    assert display.frequency_hz() == 5_024_800
    assert display.editor.isVisibleTo(display) and display.editor.text() == "5024.8"


def wheel(d, position: int, delta: int):
    pos = digit_point(d, position, True)
    event = QWheelEvent(pos, d.mapToGlobal(pos), QPoint(0, 0), QPoint(0, delta), Qt.MouseButton.NoButton,
                        Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    d.wheelEvent(event)


def test_wheel(display):
    wheel(display, 5, 120)  # 10 kHz digit, one notch up
    assert display.frequency_hz() == 5_034_800
    wheel(display, 5, -240)  # two notches down
    assert display.frequency_hz() == 5_014_800
    wheel(display, 9, 60)  # half a notch (touchpad): nothing yet
    assert display.frequency_hz() == 5_014_800
    wheel(display, 9, 60)
    assert display.frequency_hz() == 5_014_801


# -- keyboard -------------------------------------------------------------------------
def key(d, k, text=""):
    d.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier, text))


def test_keyboard_digit_selection_and_change(display):
    assert display.cursor_pos == 5
    key(display, Qt.Key.Key_Right)
    key(display, Qt.Key.Key_Up)  # 1 kHz digit
    assert display.frequency_hz() == 5_025_800
    for _ in range(20):
        key(display, Qt.Key.Key_Right)
    assert display.cursor_pos == DIGITS - 1
    key(display, Qt.Key.Key_Down)
    assert display.frequency_hz() == 5_025_799
    for _ in range(20):
        key(display, Qt.Key.Key_Left)
    assert display.cursor_pos == 0


def test_type_khz_and_enter(display):
    key(display, Qt.Key.Key_9, "9")
    assert display.editor.isVisibleTo(display) and display.editor.text() == "9"
    display.editor.setText("9650,5")
    display.editor.returnPressed.emit()
    assert display.frequency_hz() == 9_650_500
    assert not display.editor.isVisibleTo(display)
    assert display.changes[-1] == 9_650_500


def test_escape_cancels_entry(display):
    display.open_editor()
    display.editor.setText("1")
    display.eventFilter(display.editor, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert not display.editor.isVisibleTo(display) and display.frequency_hz() == 5_024_800


def test_programmatic_change_is_not_a_user_edit(display):
    seen = []
    display.frequencyChanged.connect(seen.append)
    display.set_frequency_hz(7_100_000)
    assert seen == [7_100_000] and display.changes == []


def test_paints_without_errors(display):
    display.hover = (6, True)
    assert not display.grab().isNull()


# -- S-meter --------------------------------------------------------------------------
def test_stats_window_and_reset():
    stats = SMeterStats(window_s=60)
    assert stats.levels() is None
    for t, db in ((0, -30), (10, -12), (30, -6), (61, -18)):
        stats.add(db, t)
    lv = stats.levels()  # the sample at t=0 fell out of the window
    assert (lv.now, lv.min, lv.peak) == (-18, -18, -6)
    assert lv.avg == pytest.approx(-12)
    stats.reset()
    assert stats.empty


@pytest.mark.parametrize(
    "avg_db, digit",
    [(30, 5), (10, 5), (9, 4), (0, 4), (-6, 4), (-9, 4), (-12, 3), (-18, 3), (-24, 2), (-30, 2),
     (-36, 1), (-54, 1)],
)
def test_suggested_sinpo_s(avg_db, digit):
    # ≥S9+10 → 5, S8–S9 → 4, S6–S7 → 3, S4–S5 → 2, ≤S3 → 1
    assert suggested_sinpo_s(avg_db) == digit


def test_scale():
    assert scale_x(-54) == 0 and scale_x(0) == 0.5 and scale_x(60) == 1
    assert scale_x(-100) == 0 and scale_x(100) == 1
    xs = [scale_x(db) for db in range(-54, 61, 3)]
    assert xs == sorted(xs)


def test_meter_widget_summary_and_availability(qapp):
    meter = SMeter(clock=lambda: 0.0)
    assert not meter.isEnabled() and "CAT" in meter.toolTip()
    meter.set_available(True)
    for t, db in enumerate((-12, -6, 0, 12)):
        meter.add_level(db, t)
    assert meter.summary() == "now S9+12dB · 60 s average S9 · min S7 · peak S9+12dB"
    assert not meter.grab().isNull()
    meter.set_available(False)
    assert meter.levels() is None


# -- panel integration ----------------------------------------------------------------
def test_panel_meter_resets_on_frequency_and_suggests_s(qapp, tmp_path):
    from swl_notes.ui.listening_panel import ListeningPanel
    from swl_notes.ui.spell import SpellChecker

    panel = ListeningPanel(SpellChecker(tmp_path / "d.txt"))
    panel.smeter.set_available(True)
    for t, db in enumerate((-12, -12, -6)):
        panel.smeter.add_level(db, t)
    assert panel.sinpo.boxes[0].placeholderText() == "3"  # average −10 dB ≈ S7
    for box, digit in zip(panel.sinpo.boxes[1:4], "434"):
        box.setText(digit)
    assert panel.sinpo.value() == "34343"  # empty S takes the suggestion; O = lowest
    assert panel.meter_values() == {"s_now_db": -6.0, "s_avg_db": -10.0, "s_min_db": -12.0, "s_peak_db": -6.0}
    panel.freq.set_frequency_hz(9_650_000, user=True)
    assert panel.smeter.levels() is None and panel.sinpo.boxes[0].placeholderText() == ""
    assert panel.meter_values() == {}
    assert panel.band_label.text() == "31m"


# -- SINPO ----------------------------------------------------------------------------
def test_sinpo_overall_is_the_lowest_and_read_only(qapp):
    from swl_notes.ui.fields import SinpoField

    field = SinpoField()
    overall = field.boxes[4]
    assert overall.isReadOnly() and overall.focusPolicy() == Qt.FocusPolicy.NoFocus
    for i, digit in enumerate("453"):
        field.boxes[i].setText(digit)
        field._typed(i, digit)
    assert overall.text() == "" and field.value is not None
    with pytest.raises(ValueError):
        field.value()
    field.boxes[3].setText("4")
    field._typed(3, "4")
    assert overall.text() == "3" and field.value() == "45343"
    field.boxes[1].setText("2")
    field._typed(1, "2")
    assert overall.text() == "2" and field.value() == "42342"
    for box in field.boxes[:4]:
        box.clear()
    field._typed(0, "")
    assert field.value() is None and overall.text() == ""


def test_sinpo_suggested_s_counts_for_overall(qapp):
    from swl_notes.ui.fields import SinpoField

    field = SinpoField()
    for i, digit in zip((1, 2, 3), "455"):
        field.boxes[i].setText(digit)
        field._typed(i, digit)
    assert field.boxes[4].text() == ""
    field.set_suggested_s(3)
    assert field.boxes[4].text() == "3" and field.value() == "34553"
    field.boxes[0].setText("5")
    field._typed(0, "5")
    assert field.value() == "54554"


def test_sinpo_stored_value_is_shown_as_saved(qapp):
    from swl_notes.ui.fields import SinpoField

    field = SinpoField()
    field.set_value("44344")  # saved before O was automatic
    assert [b.text() for b in field.boxes] == list("44344")


def test_sinpo_boxes_select_on_focus_and_backspace_goes_left(qapp):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QKeyEvent, QMouseEvent

    from swl_notes.ui.fields import SinpoField

    def press(box, key, text=""):
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            qapp.sendEvent(box, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier, text))

    def click(box):
        pos = QPointF(box.rect().center())
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        box.setFocus(Qt.FocusReason.MouseFocusReason)
        for kind, buttons in ((QEvent.Type.MouseButtonPress, left), (QEvent.Type.MouseButtonRelease, none)):
            qapp.sendEvent(box, QMouseEvent(kind, pos, box.mapToGlobal(pos), left, buttons,
                                            Qt.KeyboardModifier.NoModifier))
        qapp.processEvents()

    field = SinpoField()
    field.show()
    field.activateWindow()
    qapp.processEvents()
    s_box, i_box, n_box, p_box = field.boxes[:4]
    field.set_value("44344")
    click(i_box)
    assert i_box.hasFocus() and i_box.selectedText() == "4"
    press(i_box, Qt.Key.Key_2, "2")  # replaces the digit and moves on
    assert i_box.text() == "2" and n_box.hasFocus() and n_box.selectedText() == "3"
    p_box.setFocus()
    assert p_box.selectedText() == "4"
    press(p_box, Qt.Key.Key_Backspace, "\b")  # erases and stays
    assert p_box.text() == "" and p_box.hasFocus()
    press(p_box, Qt.Key.Key_Backspace, "\b")  # already empty: go left, digit kept and selected
    assert n_box.hasFocus() and n_box.selectedText() == "3"
    for box in (n_box, n_box, i_box, i_box, s_box, s_box):
        assert box.hasFocus()
        press(box, Qt.Key.Key_Backspace, "\b")
    assert s_box.hasFocus() and field.value() is None  # nowhere to go from S
    field.set_value("44344")
    p_box.clear()
    field.setReadOnly(True)
    p_box.setFocus()
    press(p_box, Qt.Key.Key_Backspace, "\b")
    assert p_box.hasFocus()
    field.hide_hint()


def test_sinpo_help_has_itu_table_and_meter_levels(qapp):
    from swl_notes.ui.fields import SinpoField

    html = SinpoField().help_html()
    for text in ("Barely audible", "Unusable", "Propagation disturbance", "Extreme", "≥ S9+10 dB", "≤ S3",
                 "lowest of S, I, N and P"):
        assert text in html
    assert html.count("<tr>") == 6 + 6


def test_band_picker_keyboard_and_click(qapp):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    from swl_notes.domain.bands import band_columns
    from swl_notes.ui.widgets.band_picker import BandPicker

    picker = BandPicker(band_columns("2"), "31m", "2")
    chosen = []
    picker.chosen.connect(chosen.append)
    assert picker.row(*picker.cursor).choice.code == "31m"
    assert not picker.find("LW").choice.available and "Region 2" in picker.find("LW").toolTip()

    def key(k):
        picker.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier))

    key(Qt.Key.Key_Up)
    assert picker.row(*picker.cursor).choice.code == "41m"
    for _ in range(4):
        key(Qt.Key.Key_Up)  # 49m, 60m, then 75m is skipped (not in Region 2): 90m, 120m
    assert picker.row(*picker.cursor).choice.code == "120m"
    key(Qt.Key.Key_Right)
    assert picker.row(*picker.cursor).choice.code == "60m-ham"  # same row on the right
    key(Qt.Key.Key_Return)
    assert [c.code for c in chosen] == ["60m-ham"]
    picker.find("FM").clicked.emit(picker.find("FM").choice)
    assert chosen[-1].start_hz == 88_000_000


def test_band_box_tunes_and_sets_mode(qapp, tmp_path):
    from swl_notes.ui.listening_panel import ListeningPanel
    from swl_notes.ui.spell import SpellChecker

    panel = ListeningPanel(SpellChecker(tmp_path / "d.txt"))
    panel.region = "2"
    panel.freq.set_frequency_hz(9_930_000)
    edited, modes = [], []
    panel.freq.edited.connect(edited.append)
    panel.modeChosen.connect(modes.append)
    picker = panel.open_band_picker()
    try:
        assert picker.current_code == "31m"
        row = picker.find("40m-ham")
        row.clicked.emit(row.choice)
    finally:
        picker.close()
    assert panel.freq.frequency_hz() == 7_000_000 and edited == [7_000_000]
    assert panel.modulation.value() == "LSB" and panel.modulation.touched and modes == ["LSB"]
    assert panel.band_label.text() == "40m" and panel.mode_badge.text() == "LSB" and panel.dirty


def test_sinpo_scale_hint(qapp):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QFocusEvent, QKeyEvent

    from swl_notes.ui.fields import SinpoField

    field = SinpoField()
    s_box, i_box = field.boxes[0], field.boxes[1]
    field.eventFilter(s_box, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    assert field.hint.isVisible() and field.hint_index == 0
    text = field.hint.text()
    assert "Signal strength" in text and "Barely audible" in text and "S9+10 dB" in text
    s_box.setText("4")
    field._typed(0, "4")  # focus moves on to I
    assert "<tr style='font-weight:bold'><td align='center'>&nbsp;4&nbsp;</td><td>Good</td>" in field.hint_html(0)
    field.eventFilter(i_box, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.OtherFocusReason))
    assert field.hint_index == 1 and "Interference" in field.hint.text() and "Severe" in field.hint.text()
    field.eventFilter(s_box, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.OtherFocusReason))
    assert field.hint.isVisible()  # leaving S after the cursor moved to I: the I guide stays
    override = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert field.eventFilter(i_box, override) and override.isAccepted()  # Esc is not "discard" here
    field.eventFilter(i_box, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert not field.hint.isVisible()
    override = QKeyEvent(QEvent.Type.ShortcutOverride, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert not field.eventFilter(i_box, override)  # guide closed: the next Esc discards as usual
    field.eventFilter(i_box, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason))
    field.eventFilter(i_box, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason))
    assert not field.hint.isVisible()


def test_station_list_stays_open_until_choice_or_typing(qapp, monkeypatch):
    from datetime import UTC, datetime

    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QFocusEvent, QKeyEvent, QMouseEvent

    from swl_notes.db.store import StationCandidate
    from swl_notes.ui.fields import StationField

    field = StationField()
    field.show()
    cands = [StationCandidate("Radio Rebelde", 5_025_000, datetime(2026, 12, 1, tzinfo=UTC), "AM", "Spanish")]
    field.set_candidates(cands)  # only the log's stations, no EiBi
    field.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.MouseFocusReason))
    qapp.processEvents()
    assert field.view().isVisible()
    field.set_candidates(list(cands))  # a refresh with the same stations leaves it open
    qapp.processEvents()
    assert field.view().isVisible()

    def key(text, k):
        return QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier, text)

    assert not field.eventFilter(field.view(), key("", Qt.Key.Key_Down))  # arrows stay in the list
    assert field.eventFilter(field.view(), key("W", Qt.Key.Key_W))  # typing: closes it, goes to the field
    qapp.processEvents()
    assert not field.view().isVisible() and field.text() == "W" and not field.is_auto

    field.set_value("")
    field.set_auto("UNID")  # e.g. a new frequency: automatic value again
    monkeypatch.setattr(field, "hasFocus", lambda: True)  # already in the field: a click opens it again
    click = QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(5, 5), QPointF(5, 5), Qt.MouseButton.LeftButton,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    field.eventFilter(field.lineEdit(), click)
    qapp.processEvents()
    assert field.view().isVisible()
    field.eventFilter(field.view(), key("T", Qt.Key.Key_T))  # replaces the automatic value
    assert field.text() == "T" and not field.is_auto
    field.set_value("Typed by me")
    field.eventFilter(field.lineEdit(), click)
    qapp.processEvents()
    assert not field.view().isVisible()  # the user's own text: no list over it
    field.hide()


def test_needle_glides_and_rests(qapp):
    from PySide6.QtCore import QCoreApplication, QElapsedTimer

    meter = SMeter(clock=lambda: 0.0)
    meter.set_available(True)
    meter.show()
    meter.add_level(-12, 0)
    assert meter.needle_db < -12  # still on its way from S0
    timer = QElapsedTimer()
    timer.start()
    while meter.glide.isActive() and timer.elapsed() < 2000:
        QCoreApplication.processEvents()
    assert meter.needle_db == -12
    assert "60 s average" in meter.toolTip() and "green triangle" in meter.toolTip()
    meter.reset()
    while meter.glide.isActive() and timer.elapsed() < 4000:
        QCoreApplication.processEvents()
    assert meter.needle_db == -54  # back to rest
    meter.close()


def test_meter_sits_left_of_the_digits(qapp, tmp_path):
    from swl_notes.ui.listening_panel import ListeningPanel
    from swl_notes.ui.spell import SpellChecker

    panel = ListeningPanel(SpellChecker(tmp_path / "d.txt"))
    row = panel.freq.parentWidget().layout()
    assert row.indexOf(panel.smeter) == 0 and row.indexOf(panel.freq) == 1
    assert panel.freq.width() == panel.freq.content_width() < 500
