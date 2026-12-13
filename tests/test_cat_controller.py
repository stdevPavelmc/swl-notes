# SPDX-License-Identifier: GPL-3.0-or-later
"""Phase 5: live CAT link (worker thread, polling, sending, reconnection) and the hamlib catalogue."""

import os
import shutil
import sys
import time

import pytest
from PySide6.QtCore import QCoreApplication

from swl_notes.cat.config import CatBackend, RadioCatConfig, cat_config_from_row
from swl_notes.cat.controller import CONNECTED, ERROR, OFF, CatController, client_timeout_s
from swl_notes.cat.hamlib_models import parse_rigctl_list, serial_ports
from swl_notes.cat.managed import free_tcp_port

needs_rigctld = pytest.mark.skipif(shutil.which("rigctld") is None, reason="rigctld not installed")
# the simulated FT-991A is a Unix pseudo-terminal (on Windows: com0com, docs/windows-roadmap.md)
needs_pty = pytest.mark.skipif(not hasattr(os, "openpty"), reason="needs a Unix pseudo-terminal")

RIGCTL_SAMPLE = """\
 Rig #  Mfg                    Model                   Version         Status      Macro
     1  Hamlib                 Dummy                   20240709.0      Stable      RIG_MODEL_DUMMY
     4  FLRig                                          20250107.0      Stable      RIG_MODEL_FLRIG
  1035  Yaesu                  FT-991                  20241118.18     Stable      RIG_MODEL_FT991
  3073  Icom                   IC-R75                  20230109.0      Stable      RIG_MODEL_ICR75
"""


def test_parse_rigctl_list():
    models = parse_rigctl_list(RIGCTL_SAMPLE)
    assert [m.number for m in models] == [1, 4, 1035, 3073]
    ft = models[2]
    assert (ft.manufacturer, ft.model, ft.status) == ("Yaesu", "FT-991", "Stable")
    assert ft.label == "Yaesu FT-991 (1035)"
    assert models[1].label == "FLRig (4)"
    assert parse_rigctl_list("garbage") == []


@pytest.mark.skipif(sys.platform == "win32", reason="/dev names and symlinks; Windows lists COM ports")
def test_serial_ports_prefers_stable_names(tmp_path):
    (tmp_path / "ttyUSB0").touch()
    (tmp_path / "ttyUSB1").touch()
    (tmp_path / "ttyS0").touch()
    (tmp_path / "ft991a").symlink_to(tmp_path / "ttyUSB0")
    (tmp_path / "serial" / "by-id").mkdir(parents=True)
    (tmp_path / "serial" / "by-id" / "usb-CP2105-port0").symlink_to(tmp_path / "ttyUSB0")
    ports = serial_ports(str(tmp_path))
    assert ports == [str(tmp_path / "ft991a"), str(tmp_path / "serial/by-id/usb-CP2105-port0"),
                     str(tmp_path / "ttyUSB0"), str(tmp_path / "ttyUSB1")]


def test_cat_config_from_row_and_timeouts():
    row = {"cat_backend": "external", "hamlib_model": None, "serial_port": None, "baud": None, "data_bits": None,
           "stop_bits": None, "parity": None, "handshake": None, "civ_address": None, "rigctld_host": "10.0.0.2",
           "rigctld_port": 4533, "poll_freq_ms": 500, "poll_level_ms": 0, "debounce_ms": 150, "timeout_ms": 800,
           "retry": 2, "write_delay_ms": 0, "post_write_delay_ms": 0}
    cfg = cat_config_from_row(row)
    assert cfg.backend == CatBackend.EXTERNAL and (cfg.host, cfg.port, cfg.poll_freq_ms) == ("10.0.0.2", 4533, 500)
    assert client_timeout_s(cfg) == pytest.approx(0.8)
    cfg.backend = CatBackend.MANAGED
    assert client_timeout_s(cfg) == pytest.approx(0.8 * 3 + 1)


def wait_until(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def controller(qapp):
    ctl = CatController()
    seen = {"freq": [], "mode": [], "level": [], "state": []}
    ctl.frequencyRead.connect(seen["freq"].append)
    ctl.modeRead.connect(seen["mode"].append)
    ctl.levelRead.connect(seen["level"].append)
    ctl.stateChanged.connect(lambda s, d: seen["state"].append(s))
    ctl.seen = seen
    yield ctl
    ctl.shutdown()


@needs_rigctld
@needs_pty
def test_managed_link_with_simulated_ft991a(controller):
    from fake_ft991 import FakeFT991

    with FakeFT991() as rig:
        cfg = RadioCatConfig(hamlib_model=1035, serial_port=rig.port, baud=38400, timeout_ms=1000, retry=1,
                             poll_freq_ms=100, poll_level_ms=100, debounce_ms=50)
        controller.start(cfg)
        assert wait_until(lambda: controller.connected), controller.detail
        assert wait_until(lambda: controller.seen["freq"] and controller.seen["mode"] and controller.seen["level"])
        assert controller.seen["freq"][0] == 11_930_000 and controller.seen["mode"][0] == "AM"
        assert controller.strength and controller.seen["level"][-1] > 0

        # Turning the dial on the radio reaches the display...
        rig.freq_a = 9_650_000
        assert wait_until(lambda: controller.seen["freq"][-1] == 9_650_000)
        rig.mode = "2"  # USB
        assert wait_until(lambda: controller.seen["mode"][-1] == "USB")

        # ...and the display reaches the radio, only once the wheel stops (debounce).
        for hz in (9_651_000, 9_652_000, 9_653_000):
            controller.request_frequency(hz)
        assert wait_until(lambda: rig.freq_a == 9_653_000)
        sent = [c for c in rig.commands if c.startswith("FA") and len(c) > 3]
        assert sent[-1] == "FA009653000" and "FA009651000" not in sent
        controller.request_mode("AM")
        assert wait_until(lambda: rig.mode_name == "AM")
        controller.tune(5_025_000, "LSB")
        assert wait_until(lambda: rig.freq_a == 5_025_000 and rig.mode_name == "LSB")

        controller.stop()
        assert wait_until(lambda: controller.state == OFF)
        assert rig.tx_attempts == []


@needs_rigctld
def test_external_link_reconnects(controller):
    """External rigctld (here a dummy we launch ourselves) going away and coming back."""
    import subprocess

    port = free_tcp_port()

    def launch():
        proc = subprocess.Popen(["rigctld", "-m", "1", "-T", "127.0.0.1", "-t", str(port)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return proc

    proc = launch()
    try:
        cfg = RadioCatConfig(backend=CatBackend.EXTERNAL, host="127.0.0.1", port=port, poll_freq_ms=100,
                             poll_level_ms=0, timeout_ms=500)
        controller.start(cfg)
        assert wait_until(lambda: controller.connected), controller.detail
        assert not controller.strength  # level polling disabled with poll_level_ms = 0
        proc.terminate()
        proc.wait()
        assert wait_until(lambda: controller.state == ERROR)
        proc = launch()
        assert wait_until(lambda: controller.connected, timeout=15), controller.detail
    finally:
        proc.terminate()
        proc.wait()
    assert controller.seen["state"].count(CONNECTED) >= 2


def test_unreachable_external_reports_error(controller):
    cfg = RadioCatConfig(backend=CatBackend.EXTERNAL, host="127.0.0.1", port=free_tcp_port(), timeout_ms=300)
    controller.start(cfg)
    assert wait_until(lambda: controller.state == ERROR)
    assert controller.detail
    controller.stop()
    assert wait_until(lambda: controller.state == OFF)
