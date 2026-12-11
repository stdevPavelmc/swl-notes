"""GQRX remote control and PipeWire recording of its output (IDEA.md §7.2, §7.3)."""

from __future__ import annotations

import sys
import time

import pytest
from PySide6.QtCore import QCoreApplication

from swl_notes.audio import pipewire
from swl_notes.cat.client import RigctldClient, RigError
from swl_notes.cat.config import CatBackend, RadioCatConfig, cat_config_from_row
from swl_notes.cat.gqrx import GqrxClient


@pytest.fixture
def gqrx():
    from fake_gqrx import FakeGqrx

    fake = FakeGqrx().start()
    yield fake
    fake.stop()


def wait_until(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_client_speaks_gqrx(gqrx):
    with GqrxClient("127.0.0.1", gqrx.port, s9_dbfs=-70.0) as client:
        assert client.get_freq() == 1_180_000
        mode = client.get_mode()
        assert (mode.raw, mode.passband_hz, mode.mode) == ("AMS", 10000, "AM")
        assert client.supports_strength()
        assert client.get_strength_db() == pytest.approx(13.1)  # −56.9 dBFS with S9 = −70 → S9+13
        client.set_freq(9_650_000)
        client.set_mode("USB")
        assert gqrx.freq == 9_650_000 and gqrx.mode == "USB"
        gqrx.mode = "WFM_ST"
        assert client.get_mode().mode == "FM"
        assert client.get_info().startswith("Gqrx")
        with pytest.raises(RigError):
            client.set_mode("DSB")  # GQRX has no such mode: RPRT 1
        client.set_freq(5_000_000)  # the link survives an error
    assert not any(c.startswith(("+", "\\")) for c in gqrx.commands)  # never rigctld's extended protocol
    assert not any(c.split()[0] in ("T", "\\set_ptt") for c in gqrx.commands)


def test_rigctld_client_cannot_talk_to_gqrx(gqrx):
    with RigctldClient("127.0.0.1", gqrx.port, timeout_s=0.5) as client, pytest.raises(RigError):
        client.get_freq()  # "+f" → RPRT 1: why GQRX needs its own client


def test_config_from_row():
    row = {"cat_backend": "external", "cat_protocol": "gqrx", "s9_dbfs": -80.0, "hamlib_model": None,
           "serial_port": None, "baud": None, "data_bits": None, "stop_bits": None, "parity": None,
           "handshake": None, "civ_address": None, "rigctld_host": "127.0.0.1", "rigctld_port": 7356}
    cfg = cat_config_from_row(row)
    assert cfg.backend == CatBackend.GQRX and cfg.port == 7356 and cfg.s9_dbfs == -80.0
    row["cat_protocol"] = "rigctld"
    assert cat_config_from_row(row).backend == CatBackend.EXTERNAL


def test_migration_adds_gqrx_columns(tmp_path):
    from swl_notes.db import Store, open_database

    store = Store(open_database(tmp_path / "db.sqlite"))
    rid = store.save_item("radio", None, {"name": "GQRX", "has_cat": 1, "cat_backend": "external",
                                          "cat_protocol": "gqrx", "rigctld_port": 7356, "s9_dbfs": -75.5})
    row = store.get_item("radio", rid)
    assert row["cat_protocol"] == "gqrx" and row["s9_dbfs"] == -75.5
    other = store.get_item("radio", store.save_item("radio", None, {"name": "PL-880"}))
    assert other["cat_protocol"] == "rigctld" and other["s9_dbfs"] == -73.0


def test_controller_follows_gqrx(qapp, gqrx):
    from swl_notes.cat.controller import CatController

    ctl = CatController()
    seen = {"freq": [], "mode": [], "level": []}
    ctl.frequencyRead.connect(seen["freq"].append)
    ctl.modeRead.connect(seen["mode"].append)
    ctl.levelRead.connect(seen["level"].append)
    try:
        ctl.start(RadioCatConfig(backend=CatBackend.GQRX, host="127.0.0.1", port=gqrx.port, s9_dbfs=-73.0,
                                 poll_freq_ms=50, poll_level_ms=50, debounce_ms=10))
        assert wait_until(lambda: seen["freq"] and seen["mode"] and seen["level"])
        assert seen["freq"][0] == 1_180_000 and seen["mode"][0] == "AM"
        assert seen["level"][0] == pytest.approx(16.1)  # −56.9 − (−73)
        ctl.request_frequency(6_000_000)
        assert wait_until(lambda: gqrx.freq == 6_000_000)
        ctl.request_mode("LSB")
        assert wait_until(lambda: gqrx.mode == "LSB")
    finally:
        ctl.shutdown()


def test_radio_form_gqrx_round_trip(qapp):
    from swl_notes.ui.settings.forms import RadioForm

    form = RadioForm()
    form.load({"name": "SDR", "has_cat": 1, "cat_backend": "external", "cat_protocol": "gqrx",
               "rigctld_host": "127.0.0.1", "rigctld_port": 7356, "s9_dbfs": -78.0})
    assert form.gqrx.isChecked() and form.gqrx_box.isEnabled() and not form.external_box.isEnabled()
    assert form.gqrx_port.value() == 7356 and form.tcp_port.value() == 4532
    v = form.values()
    assert (v["cat_backend"], v["cat_protocol"], v["rigctld_port"], v["s9_dbfs"]) == ("external", "gqrx", 7356, -78.0)
    assert form.cat_config().backend == CatBackend.GQRX and form.problem() is None
    form.external.setChecked(True)
    assert form.values()["cat_protocol"] == "rigctld" and form.values()["rigctld_port"] == 4532
    form.load({"name": "New"})
    assert form.gqrx_port.value() == 7356  # ready for GQRX's default port


def test_form_connection_test_reports_dbfs(qapp, gqrx):
    from swl_notes.ui.settings.forms import RadioForm

    form = RadioForm()
    form.load({"name": "SDR", "has_cat": 1, "cat_backend": "external", "cat_protocol": "gqrx",
               "rigctld_host": "127.0.0.1", "rigctld_port": gqrx.port, "s9_dbfs": -73.0})
    form.run_test()
    form.wait_for_test()
    assert wait_until(lambda: "✓" in form.test_result.text())
    assert "-56.9 dBFS" in form.test_result.text() and "1180" in form.test_result.text()


# -- PipeWire -----------------------------------------------------------------------------
def test_pipewire_helpers():
    import json
    import subprocess

    assert pipewire.stream_from_id("pw-stream:GQRX") == pipewire.PipeWireStream("GQRX")
    assert pipewire.stream_from_id("alsa_input.foo") is None and pipewire.stream_from_id("pw-stream:") is None
    argv = pipewire.record_argv(pipewire.PipeWireStream("GQRX"), 24000)
    assert argv[:3] == ["pw-record", "--target", "GQRX"] and "node.dont-fallback = true" in " ".join(argv)
    assert argv[-1] == "-" and "--raw" in argv and argv[argv.index("--rate") + 1] == "24000"
    dump = json.dumps([
        {"info": {"props": {"media.class": "Stream/Output/Audio", "node.name": "GQRX"}}},
        {"info": {"props": {"media.class": "Audio/Source", "node.name": "mic"}}},
        {"type": "PipeWire:Interface:Core"}])

    def run(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout=dump)

    assert pipewire.playing_streams(run) == {"GQRX"}

    def broken(argv, **kw):
        raise FileNotFoundError(argv[0])

    assert pipewire.playing_streams(broken) == set()


def test_record_a_program_stream(qapp, tmp_path, monkeypatch):
    import soundfile

    from swl_notes.audio.recorder import AudioRecorder

    # Stand-in for pw-record: 1 s of a 440 Hz tone, raw s16 mono at 24 kHz, then it waits.
    tone = ("import math,sys,struct,time\n"
            "sys.stdout.buffer.write(b''.join(struct.pack('<h', int(8000*math.sin(2*math.pi*440*i/24000)))"
            " for i in range(24000)))\nsys.stdout.flush()\ntime.sleep(30)\n")
    monkeypatch.setattr(pipewire, "available", lambda: True)
    monkeypatch.setattr(pipewire, "playing_streams", lambda: {"GQRX"})
    monkeypatch.setattr(pipewire, "record_argv", lambda stream, rate: [sys.executable, "-c", tone])
    recorder = AudioRecorder()
    done = []
    recorder.finished.connect(lambda path, seconds: done.append((path, seconds)))
    plan = recorder.start(tmp_path / "gqrx.flac", pipewire.PipeWireStream("GQRX"), settle_ms=0)
    assert (plan.rate, plan.channels, plan.decimated) == (24000, 1, False) and recorder.recording
    assert wait_until(lambda: recorder.writer is not None and recorder.writer.frames >= 24000)
    recorder.stop()
    assert done and done[0][1] == pytest.approx(1.0, abs=0.01) and not recorder.recording
    data, rate = soundfile.read(done[0][0])
    assert rate == 24000 and abs(data).max() > 0.2


def test_record_refuses_when_program_is_silent(qapp, tmp_path, monkeypatch):
    from swl_notes.audio.recorder import AudioRecorder

    monkeypatch.setattr(pipewire, "available", lambda: True)
    monkeypatch.setattr(pipewire, "playing_streams", lambda: set())
    with pytest.raises(RuntimeError, match="GQRX is not playing"):
        AudioRecorder().start(tmp_path / "x.flac", pipewire.PipeWireStream("GQRX"))
