# SPDX-License-Identifier: GPL-3.0-or-later
"""Windows build support: bundled tools, portable mode, data folder, hidden consoles, self-test."""

import json
import os
import subprocess
import sys
from pathlib import Path

from swl_notes import paths, selftest, system

SRC = Path(__file__).resolve().parent.parent / "src"


def test_bundled_tools_go_first_on_path(tmp_path):
    (tmp_path / "hamlib" / "bin").mkdir(parents=True)
    (tmp_path / "ffmpeg" / "bin").mkdir(parents=True)
    env = {"PATH": "/usr/bin"}
    dirs = system.add_bundled_tools_to_path(tmp_path, env)
    assert dirs == [tmp_path / "hamlib" / "bin", tmp_path / "ffmpeg" / "bin"]
    assert env["PATH"].split(os.pathsep) == [str(d) for d in dirs] + ["/usr/bin"]


def test_nothing_changes_when_not_frozen():
    env = {"PATH": "/usr/bin"}
    assert system.app_dir() is None  # tests run from Python, not from the Windows build
    assert system.add_bundled_tools_to_path(None, env) == [] and env == {"PATH": "/usr/bin"}
    assert system.portable_data_dir() is None


def test_portable_marker(tmp_path):
    assert system.portable_data_dir(tmp_path) is None
    (tmp_path / system.PORTABLE_MARKER).write_text("")
    assert system.portable_data_dir(tmp_path) == tmp_path / "data"


def test_default_data_dir_per_platform(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert paths.default_data_dir(windows=True) == tmp_path / "Local" / "swl-notes"
    assert paths.default_data_dir(windows=False) == tmp_path / "xdg" / "swl-notes"
    monkeypatch.setattr(system, "app_dir", lambda: tmp_path)  # the portable .zip
    (tmp_path / system.PORTABLE_MARKER).write_text("")
    assert paths.default_data_dir(windows=True) == tmp_path / "data"


def test_run_hides_console_and_decodes_utf8(monkeypatch):
    seen = {}

    def fake(argv, **kw):
        seen.update(kw)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.setattr(system, "NO_WINDOW", 0x08000000)
    system.run(["tool"], capture_output=True, text=True)
    assert seen["creationflags"] == 0x08000000
    assert seen["encoding"] == "utf-8" and seen["errors"] == "replace" and "text" not in seen


def test_run_really_runs():
    # the child prints UTF-8 (as hamlib and ffmpeg do); the console code page must not matter
    done = system.run([sys.executable, "-c", "print('ñandú')"], capture_output=True, text=True,
                      env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    assert done.returncode == 0 and done.stdout.strip() == "ñandú"


def test_restart_argv_frozen(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\SWL Notes\swl-notes.exe")
    monkeypatch.setattr(sys, "argv", [r"C:\SWL Notes\swl-notes.exe", "--data-dir", "D:\\log"])
    assert system.restart_argv() == (r"C:\SWL Notes\swl-notes.exe", ["--data-dir", "D:\\log"])


def _self_test(tmp_path, env_path=None):
    """Run ``swl-notes --self-test`` in its own process (it starts Qt multimedia and translators)."""
    out = tmp_path / "report.json"
    env = dict(os.environ, PYTHONPATH=str(SRC), QT_QPA_PLATFORM="offscreen")
    if env_path is not None:
        env["PATH"] = env_path
    done = subprocess.run([sys.executable, "-m", "swl_notes", "--self-test", str(out)], env=env,
                          capture_output=True, timeout=120)
    data = json.loads(out.read_text(encoding="utf-8"))
    return done.returncode, data, {c["name"]: c for c in data["checks"]}


def test_self_test_report(tmp_path):
    code, data, checks = _self_test(tmp_path)
    assert set(checks) == {name for name, _check, _req in selftest.CHECKS}
    for name in ("database", "translations", "flac", "multimedia", "data_folder"):
        assert checks[name]["required"] and checks[name]["ok"], checks[name]
    assert code == (0 if data["ok"] else 1) and data["version"] and not data["frozen"]
    if checks["rigctld"]["ok"]:  # hamlib installed: the dummy radio answered
        assert str(selftest.TEST_FREQ_HZ) in checks["rigctld"]["detail"]


def test_self_test_bundled_requires_hamlib_and_ffmpeg(monkeypatch):
    monkeypatch.setenv("PATH", "")  # nothing found
    results = {c.name: c for c in selftest.run_checks(bundled=True, only=selftest.BUNDLED)}
    assert set(results) == selftest.BUNDLED and all(c.required for c in results.values())
    assert not any(results[name].ok for name in ("hamlib_models", "rigctld", "ffmpeg"))


def test_com_ports_in_number_order():
    from swl_notes.cat.hamlib_models import serial_ports, windows_com_ports

    assert windows_com_ports(["COM10", "COM3", " com4 ", r"\Device\Serial0"]) == ["COM3", "COM4", "COM10"]
    if sys.platform != "win32":
        assert serial_ports(windows=True) == []  # no registry here: an empty list, no error


def test_com10_and_above_get_the_device_prefix():
    from swl_notes.cat.managed import hamlib_serial_path

    assert hamlib_serial_path("COM10", windows=True) == r"\\.\COM10"
    assert hamlib_serial_path("com3", windows=True) == "com3"
    assert hamlib_serial_path("COM12", windows=False) == "COM12"
    assert hamlib_serial_path("/dev/ttyUSB0", windows=True) == "/dev/ttyUSB0"


def test_locked_files_are_retried_on_windows(tmp_path):
    src, dst = tmp_path / "a.tmp", tmp_path / "a.flac"
    src.write_text("new")
    real, calls, slept = os.replace, [], []

    def flaky(a, b):
        calls.append(a)
        if len(calls) < 3:
            raise PermissionError("in use by another process")
        real(a, b)

    system._retry_locked(flaky, src, dst, windows=True, sleep=slept.append)
    assert dst.read_text() == "new" and len(calls) == 3 and slept == list(system.LOCK_RETRY_DELAYS[:2])


def test_locked_files_give_up_and_linux_does_not_wait():
    def locked(*_a):
        raise PermissionError("in use")

    slept = []
    try:
        system._retry_locked(locked, windows=True, sleep=slept.append)
    except PermissionError:
        pass
    assert slept == list(system.LOCK_RETRY_DELAYS)
    slept.clear()
    try:
        system._retry_locked(locked, windows=False, sleep=slept.append)
    except PermissionError:
        pass
    assert slept == []


def test_unlink_and_rmtree(tmp_path):
    f = tmp_path / "x.flac"
    f.write_text("x")
    system.unlink(f)
    system.unlink(f)  # already gone: no error
    (tmp_path / "share" / "L1").mkdir(parents=True)
    system.rmtree(tmp_path / "share")
    assert not f.exists() and not (tmp_path / "share").exists()
