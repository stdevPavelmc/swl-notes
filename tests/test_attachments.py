# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 6: attachments service (pending files, commit, discard, rename, delete, recovery)."""

import re
from datetime import UTC, datetime

import numpy as np
import pytest
import soundfile

from swl_notes.db import Store, open_database
from swl_notes.domain.attachments import PENDING_DIR, AttachmentService, kind_for
from swl_notes.domain.sessions import Equipment, SessionService


@pytest.fixture
def env(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    store = Store(conn)
    trashed = []

    def trash(path):
        trashed.append(path.name)
        path.unlink()
        return True

    clock = lambda: datetime(2026, 2, 1, 21, 41, 5, tzinfo=UTC)  # noqa: E731
    service = AttachmentService(store, tmp_path, trash=trash, clock=clock)
    lid = SessionService(store, clock).save_new_listening(
        5_024_800, Equipment(None, None, None, None), clock(), station="Radio Rebelde").listening_id
    yield service, store, lid, tmp_path, trashed
    conn.close()


def flac(path, seconds=1.5, rate=24000):
    soundfile.write(str(path), np.zeros(int(seconds * rate), dtype=np.int16), rate, format="FLAC")


def png(path):
    path.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    return path


def test_kind_for():
    from pathlib import Path

    assert kind_for(Path("a.FLAC")) == "audio"
    assert kind_for(Path("x.jpeg")) == kind_for(Path("x.webp")) == "image"
    assert kind_for(Path("x.gif")) == "image" and kind_for(Path("talk.MP3")) == "audio"
    assert kind_for(Path("qsl.pdf")) == kind_for(Path("README")) == "file"


def test_commit_moves_files_to_their_place(env):
    service, store, lid, root, _ = env
    rec_path = service.new_recording_path()
    assert rec_path.parent == root / PENDING_DIR
    flac(rec_path)
    rec = service.recording_done(rec_path, 1.5, 24000)
    img = service.add_image_file(png(root / "waterfall.png"))
    assert img.label == "waterfall.png" and (root / "waterfall.png").exists()  # the original is copied
    ids = service.commit(lid, [rec, img])
    atts = store.attachments(lid)
    assert [a.id for a in atts] == ids
    rec_name = "multimedia/2026/02/01/5024.8_Radio-Rebelde_02s_20260201-2141z_001.flac"
    assert [a.rel_path for a in atts] == [rec_name, "multimedia/2026/02/01/L000001_img1.png"]
    assert atts[0].duration_s == 1.5 and atts[0].sample_rate == 24000 and atts[1].label == "waterfall.png"
    assert all(service.absolute(a).exists() for a in atts)
    assert not rec_path.exists() and list((root / PENDING_DIR).iterdir()) == []
    # A number whose file is still on disk (trash failed) is never reused.
    service.trash = lambda path: False
    service.deleter.trash = service.trash
    service.delete(service.plan_delete(ids[0]))
    assert (root / rec_name).exists()
    rec2 = service.new_recording_path()
    flac(rec2)
    service.commit(lid, [service.recording_done(rec2, 1.5, 24000)])
    assert store.attachments(lid)[-1].rel_path.endswith("_20260201-2141z_002.flac")


def test_failed_commit_puts_files_back(env, monkeypatch):
    service, store, lid, root, _ = env
    first = service.add_image_bytes(b"one", ".png")
    second = service.add_image_bytes(b"two", ".png")

    calls = []
    real = store.add_attachment

    def failing(*args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("disk full")
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "add_attachment", failing)
    with pytest.raises(RuntimeError):
        service.commit(lid, [first, second])
    assert first.path.exists() and second.path.exists()
    assert store.attachments(lid) == []


def test_discard_and_rename_and_delete(env):
    service, store, lid, root, trashed = env
    pending = service.add_image_bytes(b"x", ".png", label="Pasted image")
    assert service.discard([pending]) == [] and not pending.path.exists() and len(trashed) == 1
    img = service.add_image_bytes(b"y", ".webp")
    (att_id,) = service.commit(lid, [img])
    service.rename(att_id, "  Waterfall 5025  ")
    assert store.get_attachment(att_id).label == "Waterfall 5025"
    service.rename(att_id, "")
    assert store.get_attachment(att_id).label is None
    plan = service.plan_delete(att_id)
    assert plan.summary()["images"] == 1
    service.delete(plan)
    assert store.attachments(lid) == [] and store.get_listening(lid) is not None  # the listening stays


def test_recover_pending_after_a_crash(env):
    service, store, lid, root, _ = env
    rec = service.new_recording_path()
    flac(rec, seconds=2.0)
    img = service.add_image_bytes(b"z", ".jpg")
    (root / PENDING_DIR / "empty.flac").write_bytes(b"")  # interrupted before any audio: ignored
    (root / PENDING_DIR / "x.flac.tmp").write_text("?")  # half-written normalization: ignored
    notes = root / PENDING_DIR / "notes.txt"
    notes.write_text("QSL details")  # any file can be an attachment
    found = service.recover_pending()
    assert [f.path for f in found] == sorted([rec, img.path, notes])
    assert next(f for f in found if f.path == notes).kind == "file"
    audio = next(f for f in found if f.kind == "audio")
    assert audio.duration_s == pytest.approx(2.0) and audio.sample_rate == 24000


def test_upgrade_adds_attachment_label(tmp_path):
    conn = open_database(tmp_path / "db.sqlite")
    cols = [r[1] for r in conn.execute("PRAGMA table_info(attachment)")]
    assert "label" in cols
    conn.close()


# -- main window ----------------------------------------------------------------------
@pytest.fixture
def window_env(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication, QMessageBox

    from swl_notes.ui.main_window import MainWindow
    from swl_notes.ui.settings.wizard import FIRST_RUN_SETTING

    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Cancel)
    conn = open_database(tmp_path / "db.sqlite")
    store = Store(conn)
    store.set_setting(FIRST_RUN_SETTING, "1")
    trashed = []

    def make():
        w = MainWindow(store, tmp_path, "en")

        def trash(path):
            trashed.append(path.name)
            path.unlink()
            return True

        w.attachment_service.trash = w.attachment_service.deleter.trash = trash
        return w

    window = make()
    window.make = make
    yield window, store, tmp_path, trashed
    window.panel.dirty = False
    window.panel.pending = []
    window.close()
    window.shutdown()
    window.deleteLater()
    QApplication.processEvents()
    conn.close()


def real_png(path, w=32, h=20):
    from PySide6.QtGui import QColor, QImage

    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(QColor("navy"))
    image.save(str(path))
    return path


def test_image_then_save_goes_with_the_listening(window_env):
    window, store, root, _ = window_env
    panel = window.panel
    panel.freq.set_frequency_hz(5_024_800, user=True)
    window.add_image_files([real_png(root / "waterfall.png"), root / "missing.txt"])
    assert len(panel.pending) == 1 and panel.dirty  # a file that does not exist is reported, not added
    assert panel.attachments.title.text() == "Attachments (1)"
    assert panel.attachments.list.item(0).text().startswith("waterfall.png\n")
    assert window.save()
    (lst,) = store.listenings()
    (att,) = store.attachments(lst.id)
    assert att.rel_path.endswith("L000001_img1.png") and att.label == "waterfall.png"
    assert panel.pending == [] and panel.attachments.list.count() == 0  # fresh New listening
    window.view_listening(lst.id)
    assert panel.attachments.list.count() == 1 and panel.attachments.list.entries[0].saved


def test_recording_finished_becomes_pending_and_play_target(window_env):
    window, store, root, _ = window_env
    path = window.attachment_service.new_recording_path()
    flac(path, seconds=3)
    window.recorder.max_seconds = 120
    window._recording_finished(str(path), 3.0)
    entry = window._play_target()
    assert entry is not None and entry.kind == "audio" and entry.number == 1
    assert "#1 · 0:03" in window.panel.play_button.button.text()
    assert window.panel.attachments.list.item(0).text().startswith("Recording #1\n0:03")
    window.panel.freq.set_frequency_hz(9_650_000, user=True)
    assert window.save()
    (att,) = store.attachments(store.listenings()[0].id)
    assert att.kind == "audio" and att.duration_s == 3.0 and re.search(r"/9650_UNID_03s_\d{8}-\d{4}z_001\.flac$", att.rel_path) is not None


def test_recording_without_device_is_reported(window_env, monkeypatch):
    window, store, root, _ = window_env
    notes = []
    monkeypatch.setattr(window, "notify", notes.append)

    def fail(*a, **k):
        raise RuntimeError("no audio input device available")

    monkeypatch.setattr(window.recorder, "start", fail)
    window.record_toggle()
    assert notes and "Cannot record" in notes[0]
    assert list((root / PENDING_DIR).iterdir()) == []


def test_discard_sends_pending_to_trash(window_env, monkeypatch):
    window, store, root, trashed = window_env
    monkeypatch.setattr(window, "_ask", lambda *a, **k: True)
    window.add_image_files([real_png(root / "a.png")])
    window.discard()
    assert window.panel.pending == [] and len(trashed) == 1 and not window.panel.dirty


def test_leaving_with_pending_discard_trashes_them(window_env, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    window, store, root, trashed = window_env
    sid = SessionService(store).save_new_listening(
        7_100_000, Equipment(None, None, None, None), datetime(2026, 2, 1, 21, 0, tzinfo=UTC)).listening_id
    window.reload_tree()
    window.add_image_files([real_png(root / "a.png")])
    monkeypatch.setattr(QMessageBox, "exec", lambda self: QMessageBox.StandardButton.Discard)
    assert window.view_listening(sid)
    assert len(trashed) == 1 and window.panel.pending == []


def test_rename_and_delete_saved_attachment(window_env, monkeypatch):
    window, store, root, trashed = window_env
    window.panel.freq.set_frequency_hz(6_000_000, user=True)
    window.add_image_files([real_png(root / "w.png")])
    window.save()
    lid = store.listenings()[0].id
    window.view_listening(lid)
    entry = window.panel.attachments.list.entries[0]
    window.set_entry_label(entry, "Waterfall 6000")
    assert store.attachments(lid)[0].label == "Waterfall 6000"
    assert window.panel.attachments.list.item(0).text().startswith("Waterfall 6000")
    monkeypatch.setattr(window, "confirm_delete", lambda plan: plan.summary()["images"] == 1)
    window.delete_entry(window.panel.attachments.list.entries[0])
    assert store.attachments(lid) == [] and trashed == ["L000001_img1.png"]


def test_pending_files_are_recovered_on_start(window_env):
    window, store, root, _ = window_env
    path = window.attachment_service.new_recording_path()
    flac(path, seconds=1)
    other = window.make()
    try:
        assert len(other.panel.pending) == 1 and other.panel.dirty
        assert other.panel.attachments.list.count() == 1
    finally:
        other.panel.dirty = False
        other.panel.pending = []
        other.shutdown()


def test_pasted_image_and_comments_drop(window_env):
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QColor, QImage

    window, store, root, _ = window_env
    image = QImage(16, 16, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    mime = QMimeData()
    mime.setImageData(image)
    window.panel.comments.insertFromMimeData(mime)  # pasting an image on the comments
    assert window.panel.comments.toPlainText() == ""
    assert len(window.panel.pending) == 1 and window.panel.pending[0].label.startswith("Pasted image")
    files = QMimeData()
    files.setUrls([QUrl.fromLocalFile(str(real_png(root / "drop.png")))])
    window.images_from_mime(files)
    assert [f.label for f in window.panel.pending][-1] == "drop.png"
    text = QMimeData()
    text.setText("QSB")
    window.panel.comments.insertFromMimeData(text)
    assert window.panel.comments.toPlainText() == "QSB"


# -- normalization ----------------------------------------------------------------------
def tone(path, amplitude, seconds=0.5, rate=24000):
    t = np.arange(int(seconds * rate)) / rate
    soundfile.write(str(path), (amplitude * np.sin(2 * np.pi * 1000 * t)).astype(np.int16), rate,
                    format="FLAC", subtype="PCM_16")


def peak_dbfs(path):
    data, _ = soundfile.read(str(path), dtype="int16")
    return 20 * np.log10(np.abs(data.astype(np.int32)).max() / 32768)


def test_normalize_raises_quiet_and_lowers_full_scale(tmp_path):
    from swl_notes.audio.flac import normalize_flac

    quiet, loud, silent = tmp_path / "q.flac", tmp_path / "l.flac", tmp_path / "s.flac"
    tone(quiet, 3000)
    tone(loud, 32767)
    flac(silent)
    assert normalize_flac(quiet) > 19
    assert abs(peak_dbfs(quiet) + 1.0) < 0.01
    assert normalize_flac(loud) < 0
    assert abs(peak_dbfs(loud) + 1.0) < 0.01
    assert normalize_flac(silent) is None
    assert soundfile.info(str(quiet)).samplerate == 24000 and not list(tmp_path.glob("*.tmp"))


def test_recording_normalized_only_when_enabled(window_env, monkeypatch):
    window, store, root, _ = window_env
    notes = []
    monkeypatch.setattr(window, "notify", notes.append)
    window.recorder.max_seconds = 120
    for setting in ("0", "1"):
        store.set_setting("rec_normalize", setting)
        path = window.attachment_service.new_recording_path()
        tone(path, 3000)
        window._recording_finished(str(path), 0.5)
        level = peak_dbfs(window.panel.pending[-1].path)
        if setting == "0":
            assert level < -20 and "normalized" not in notes[-1]
        else:
            assert abs(level + 1.0) < 0.01 and "normalized +19.8 dB" in notes[-1]


def test_audio_tab_saves_normalize(qapp, tmp_path):
    from swl_notes.ui.settings.dialog import AudioTab

    store = Store(open_database(tmp_path / "db.sqlite"))
    tab = AudioTab()
    tab.load(store)
    assert not tab.normalize.isChecked()
    tab.normalize.setChecked(True)
    tab.save(store)
    assert store.get_setting("rec_normalize") == "1"
    again = AudioTab()
    again.load(store)
    assert again.normalize.isChecked()
    tab.stop()
    again.stop()



# -- paste and other files ----------------------------------------------------------------
def test_any_file_attaches_and_is_saved(window_env):
    window, store, root, trashed = window_env
    pdf = root / "QSL card.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    window.panel.freq.set_frequency_hz(6_000_000, user=True)
    window.add_image_files([pdf])
    (entry,) = window.panel.attachments.list.entries
    assert entry.kind == "file" and entry.label == "QSL card.pdf"
    assert window.panel.attachments.list.item(0).text().startswith("QSL card.pdf\n")
    assert window._play_target() is None  # not audio
    window.save()
    lid = store.listenings()[0].id
    (att,) = store.attachments(lid)
    assert att.kind == "file" and att.rel_path.endswith("L000001_file1.pdf")
    assert "📎" in window.tree.listening_label(store.listenings()[0], {"file"})
    plan = window.attachment_service.plan_delete(att.id)
    assert plan.summary()["files"] == 1 and "1 file" in window.describe_plan(plan)
    window.attachment_service.delete(plan)
    assert trashed == ["L000001_file1.pdf"]


def test_paste_from_clipboard_screen_capture_and_copied_files(window_env):
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication

    window, store, root, _ = window_env
    notes = []
    window.notify = notes.append
    clipboard = QApplication.clipboard()
    capture = QImage(40, 30, QImage.Format.Format_RGB32)
    capture.fill(QColor("green"))
    clipboard.setImage(capture)  # a screen capture (PrtSc → clipboard)
    window.panel.attachments.list.pasteRequested.emit()
    assert window.panel.pending[-1].kind == "image" and window.panel.pending[-1].label.startswith("Pasted image")
    log = root / "decode.txt"
    log.write_text("ALE 12345")
    copied = QMimeData()  # Copy in the file manager
    copied.setUrls([QUrl.fromLocalFile(str(log)), QUrl.fromLocalFile(str(real_png(root / "w.png")))])
    clipboard.setMimeData(copied)
    menu = window.panel.attachments.list.build_menu(None)
    paste = next(a for a in menu.actions() if a.text() == "Paste")
    assert paste.isEnabled()
    paste.trigger()
    assert [f.kind for f in window.panel.pending] == ["image", "file", "image"]
    assert notes[-1] == "2 attachments added"
    clipboard.setText("just text")
    assert not window.panel.attachments.list.build_menu(None).actions()[0].isEnabled()
    window.paste_image()
    assert "no image or file" in notes[-1]


def test_ctrl_v_in_attachments_list_pastes(window_env):
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QColor, QImage, QKeyEvent
    from PySide6.QtWidgets import QApplication

    window, store, root, _ = window_env
    capture = QImage(8, 8, QImage.Format.Format_RGB32)
    capture.fill(QColor("blue"))
    QApplication.clipboard().setImage(capture)
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    window.panel.attachments.list.keyPressEvent(event)
    assert len(window.panel.pending) == 1


def test_migration_v4_keeps_attachments(tmp_path):
    import sqlite3

    from swl_notes.db.database import MIGRATIONS, migrate

    conn = sqlite3.connect(tmp_path / "old.sqlite", isolation_level=None)
    conn.row_factory = sqlite3.Row
    for step in MIGRATIONS[:3]:
        step(conn, "en")
    conn.execute("PRAGMA user_version = 3")
    conn.execute("INSERT INTO session (id, started_utc) VALUES (1, '2026-02-01T21:00:00Z')")
    conn.execute("INSERT INTO listening (id, session_id, created_utc, updated_utc, freq_hz, band, station)"
                 " VALUES (1, 1, '2026-02-01T21:00:00Z', '2026-02-01T21:00:00Z', 5025000, '60m', 'X')")
    conn.execute("INSERT INTO attachment (id, listening_id, kind, rel_path, created_utc, label)"
                 " VALUES (7, 1, 'image', 'multimedia/a.png', '2026-02-01T21:00:00Z', 'wf')")
    migrate(conn)
    row = conn.execute("SELECT * FROM attachment").fetchone()
    assert (row["id"], row["kind"], row["label"]) == (7, "image", "wf")
    conn.execute("INSERT INTO attachment (listening_id, kind, rel_path, created_utc)"
                 " VALUES (1, 'file', 'multimedia/b.pdf', '2026-02-01T21:00:00Z')")
    conn.close()


def test_record_and_play_right_click_lists_recordings(window_env, monkeypatch):
    from PySide6.QtCore import QPoint

    window, store, root, _ = window_env
    played = []
    monkeypatch.setattr(window.player, "play", lambda path, dev=None: played.append(path.name))
    menu = window.recordings_menu()
    texts = [a.text() for a in menu.actions() if not a.isSeparator()]
    assert texts == ["No recordings yet", "New recording  (Ctrl+R)"] and not menu.actions()[0].isEnabled()
    window.recorder.max_seconds = 120
    for seconds in (2, 4):
        path = window.attachment_service.new_recording_path()
        flac(path, seconds=seconds)
        window._recording_finished(str(path), float(seconds))
    window.add_image_files([real_png(root / "w.png")])  # images are not listed
    menu = window.recordings_menu()
    items = [a for a in menu.actions() if a.isCheckable()]
    assert [a.text().split(" · ")[:2] for a in items] == [["Recording #1", "0:02"], ["Recording #2", "0:04"]]
    items[0].trigger()
    assert played == [window.panel.pending[0].path.name]
    shown = []
    window.panel.play_button.menuRequested.disconnect()  # the real handler would open a modal menu
    window.panel.play_button.menuRequested.connect(shown.append)
    window.panel.play_button.button.customContextMenuRequested.emit(QPoint(3, 3))  # right click
    assert len(shown) == 1 and isinstance(shown[0], QPoint)



def test_recording_names(env):
    from swl_notes.domain.attachments import duration_tag, recording_name, station_slug

    assert recording_name(1_180_000, "Radio Martí", 125, datetime(2026, 12, 10, 1, 13, 40, tzinfo=UTC), 1) == (
        "1180_Radio-Martí_02m_20261210-0113z_001.flac")
    assert station_slug('  R. Rebelde / CMBC: "La Habana"? ') == "R.-Rebelde-CMBC-La-Habana"
    assert station_slug("WTWW Lebanon, TN") == "WTWW-Lebanon-TN" and station_slug("A; B") == "A-B"
    assert station_slug("Radio_Habana  Cuba") == "Radio-Habana-Cuba" and station_slug(" / ") == "UNID"
    assert [duration_tag(s) for s in (0, 44.4, 59.6, 89, 91, 600)] == ["00s", "44s", "01m", "01m", "02m", "10m"]

    service, store, lid, root, _ = env  # Radio Rebelde, 5024.8 kHz, 2026-02-01 21:41
    names = []
    for seconds in (65, 130):
        path = service.new_recording_path()
        flac(path)
        service.commit(lid, [service.recording_done(path, seconds, 24000)])
        names.append(store.attachments(lid)[-1].rel_path.rsplit("/", 1)[1])
    assert names[0].startswith("5024.8_Radio-Rebelde_01m_2026020") and names[0].endswith("z_001.flac")
    assert names[1].startswith("5024.8_Radio-Rebelde_02m_") and names[1].endswith("z_002.flac")
    other = store.add_listening(store.get_listening(lid).session_id, datetime(2026, 2, 1, 21, 50, tzinfo=UTC),
                                6_000_000, station="Radio Habana Cuba")
    path = service.new_recording_path()
    flac(path)
    service.commit(other, [service.recording_done(path, 30, 24000)])
    assert store.attachments(other)[0].rel_path.endswith("_001.flac")  # counted per station
    flac(root / "my capture.flac")
    dropped = service.add_file(root / "my capture.flac")  # brought from the PC: keeps L-numbering
    service.commit(other, [dropped])
    assert store.attachments(other)[-1].rel_path.endswith("L000002_rec1.flac")


def test_old_recordings_get_the_new_names(env):
    service, store, lid, root, _ = env  # Radio Rebelde, 5024.8 kHz, 2026-02-01 21:41
    folder = root / "multimedia/2026/02/01"
    folder.mkdir(parents=True)
    old = []
    for n, (end, secs) in enumerate(((datetime(2026, 2, 1, 21, 45, 30, tzinfo=UTC), 90.0),
                                     (datetime(2026, 2, 1, 21, 43, 0, tzinfo=UTC), 30.0)), start=1):
        rel = f"multimedia/2026/02/01/L000001_rec{n}.flac"
        flac(root / rel)
        old.append(store.add_attachment(lid, "audio", rel, end, secs, 24000))
    flac(folder / "L000001_rec3.flac")
    dropped = store.add_attachment(lid, "audio", "multimedia/2026/02/01/L000001_rec3.flac",
                                   datetime(2026, 2, 1, 21, 50, tzinfo=UTC), 10.0, 24000)
    store.set_attachment_label(dropped, "from the pc.flac")  # brought from the PC: stays
    gone = store.add_attachment(lid, "audio", "multimedia/2026/02/01/L000001_rec4.flac",
                                datetime(2026, 2, 1, 21, 55, tzinfo=UTC), 10.0, 24000)  # file missing

    renamed = service.rename_old_recordings()
    by_id = {a.id: a.rel_path for a in store.attachments(lid)}
    assert by_id[old[1]] == "multimedia/2026/02/01/5024.8_Radio-Rebelde_30s_20260201-2142z_001.flac"  # oldest
    assert by_id[old[0]] == "multimedia/2026/02/01/5024.8_Radio-Rebelde_02m_20260201-2144z_002.flac"
    assert by_id[dropped].endswith("L000001_rec3.flac") and by_id[gone].endswith("L000001_rec4.flac")
    assert len(renamed) == 2 and all((root / new).is_file() and not (root / old_).exists() for old_, new in renamed)
    assert service.rename_old_recordings() == []  # nothing left to do on the next start


def test_layout_record_after_sinpo_and_blocks_of_equal_height(window_env):
    from PySide6.QtWidgets import QApplication

    window, *_ = window_env
    panel = window.panel
    area = panel.attachments
    window.resize(1400, 900)
    window.show()
    QApplication.processEvents()
    record, info, image = area.record_button, panel.sinpo.info, area.image_button
    # Record sits right of the SINPO ⓘ, on the same row
    assert record.mapTo(panel, record.rect().topLeft()).x() > info.mapTo(panel, info.rect().topRight()).x()
    assert abs(record.mapTo(panel, record.rect().center()).y() - info.mapTo(panel, info.rect().center()).y()) < 12
    # Image heads the column right of the list, as wide as the email buttons
    assert image.parent() is area and image.width() == area.email_button.width()
    assert image.geometry().bottom() < area.email_station_button.geometry().top()
    assert image.mapTo(area, image.rect().topLeft()).x() > area.list.geometry().right()
    # the comments block and the attachments block (list + buttons) share the free height evenly
    for height in (900, 1100):
        window.resize(1400, height)
        QApplication.processEvents()
        assert abs(panel.comments.height() - area.height()) <= 1
        assert area.list.height() == area.height()
    window.hide()
