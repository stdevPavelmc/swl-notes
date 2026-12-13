# SPDX-License-Identifier: GPL-3.0-or-later
"""CAT client tests against hamlib's dummy rig (model 1), launched as a managed rigctld."""

import os
import shutil
import time

import pytest

from swl_notes.cat import (
    CatBackend,
    RadioCatConfig,
    RigctldClient,
    RigctldProcess,
    RigError,
    format_s_meter,
    normalize_mode,
    s_units,
)
from swl_notes.cat.managed import rigctld_command

needs_rigctld = pytest.mark.skipif(shutil.which("rigctld") is None, reason="rigctld not installed")
# the simulated FT-991A is a Unix pseudo-terminal (on Windows: com0com, docs/windows-roadmap.md)
needs_pty = pytest.mark.skipif(not hasattr(os, "openpty"), reason="needs a Unix pseudo-terminal")


@pytest.fixture
def dummy_rig():
    proc = RigctldProcess(RadioCatConfig(backend=CatBackend.MANAGED, hamlib_model=1))
    port = proc.start()
    client = RigctldClient("127.0.0.1", port, timeout_s=2)
    client.connect()
    yield client, proc
    client.close()
    proc.stop()


@needs_rigctld
def test_freq_roundtrip(dummy_rig):
    client, _ = dummy_rig
    client.set_freq(5_024_800)
    assert client.get_freq() == 5_024_800


@needs_rigctld
def test_mode_roundtrip_and_normalization(dummy_rig):
    client, _ = dummy_rig
    client.set_mode("AM")
    info = client.get_mode()
    assert info.raw == "AM" and info.mode == "AM" and info.passband_hz >= 0  # dummy rig reports 0 = default
    client.set_mode("PKTUSB")
    assert client.get_mode().mode == "USB"


@needs_rigctld
def test_strength_supported_and_readable(dummy_rig):
    client, _ = dummy_rig
    assert client.supports_strength()
    assert isinstance(client.get_strength_db(), int)


@needs_rigctld
def test_error_code_raises(dummy_rig):
    client, _ = dummy_rig
    with pytest.raises(RigError) as err:
        client.command("l FOOBAR")
    assert err.value.code is not None and err.value.code < 0


@needs_rigctld
def test_external_client_and_process_stop(dummy_rig):
    _, proc = dummy_rig
    # A second, independent client on the same rigctld (what the "external" backend does).
    # rigctld occasionally resets a freshly accepted second connection (seen ~1 run in 25); the
    # app's CAT link reconnects on its own, so here one retry is allowed.
    for attempt in range(2):
        try:
            with RigctldClient("127.0.0.1", proc.port, timeout_s=2) as other:
                assert other.get_freq() > 0
            break
        except RigError:
            if attempt:
                raise
            time.sleep(0.2)
    proc.stop()
    assert not proc.running
    with pytest.raises(RigError):
        RigctldClient("127.0.0.1", proc.port, timeout_s=0.5).connect()


def test_client_has_no_transmit_commands():
    forbidden = {"set_ptt", "ptt", "send_morse", "send_cw", "transmit", "set_split"}
    assert not forbidden & {name.lower() for name in dir(RigctldClient)}


def test_rigctld_command_line():
    cfg = RadioCatConfig(
        hamlib_model=1035, serial_port="/dev/ttyUSB0", baud=38400, data_bits=8, stop_bits=2,  # FT-991A
        parity="None", handshake="Hardware", timeout_ms=1500, retry=3,
    )
    argv = rigctld_command(cfg, 45000)
    assert argv[1:] [:6] == ["-m", "1035", "-T", "127.0.0.1", "-t", "45000"]
    assert ["-r", "/dev/ttyUSB0"] == argv[argv.index("-r") : argv.index("-r") + 2]
    assert ["-s", "38400"] == argv[argv.index("-s") : argv.index("-s") + 2]
    conf = argv[argv.index("-C") + 1]
    for item in ("timeout=1500", "retry=3", "data_bits=8", "stop_bits=2", "serial_parity=None", "serial_handshake=Hardware"):
        assert item in conf.split(",")


@pytest.mark.parametrize(
    "raw, expected",
    [("AM", "AM"), ("SAM", "AM"), ("AMS", "AM"), ("WFM", "FM"), ("CWR", "CW"),
     ("PKTLSB", "LSB"), ("usb", "USB"), ("RTTY", "RTTY")],
)
def test_normalize_mode(raw, expected):
    assert normalize_mode(raw) == expected


@pytest.mark.parametrize(
    "db, text", [(0, "S9"), (-12, "S7"), (-6, "S8"), (-54, "S0"), (-80, "S0"), (10, "S9+10dB"), (30, "S9+30dB")]
)
def test_format_s_meter(db, text):
    assert format_s_meter(db) == text


def test_s_units_scale():
    assert s_units(0) == 9
    assert s_units(-6) == 8
    assert s_units(20) == 9


@needs_rigctld
@needs_pty
def test_managed_rigctld_with_simulated_ft991a():
    """Managed backend end to end: rigctld model 1035 (FT-991) on a pty driven by an emulator."""
    from fake_ft991 import FakeFT991

    with FakeFT991() as rig:
        cfg = RadioCatConfig(hamlib_model=1035, serial_port=rig.port, baud=38400, timeout_ms=1000, retry=1)
        with RigctldProcess(cfg) as proc, RigctldClient("127.0.0.1", proc.port, timeout_s=5) as client:
            assert client.get_info() == "ID0670"
            assert client.get_freq() == 11_930_000
            assert client.get_mode().mode == "AM"
            assert client.supports_strength()
            assert client.get_strength_db() > 0  # raw 160 is above S9
            client.set_freq(9_650_000)
            assert rig.freq_a == 9_650_000 and client.get_freq() == 9_650_000
            client.set_mode("USB")
            assert rig.mode_name == "USB" and client.get_mode().mode == "USB"
        assert not proc.running
        assert rig.tx_attempts == []
