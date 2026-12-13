# SPDX-License-Identifier: GPL-3.0-or-later
"""Launch and supervise a private rigctld process (the "managed" CAT backend)."""

from __future__ import annotations

import re
import shutil
import socket
import subprocess
import time

from swl_notes import system
from swl_notes.cat.config import RadioCatConfig


def free_tcp_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return sock.getsockname()[1]


def hamlib_serial_path(port: str, windows: bool | None = None) -> str:
    """Windows reaches COM10 and above only as ``\\\\.\\COM10``; other names pass unchanged."""
    match = re.fullmatch(r"COM(\d+)", port.strip(), re.I)
    if (system.IS_WINDOWS if windows is None else windows) and match and int(match.group(1)) >= 10:
        return rf"\\.\COM{match.group(1)}"
    return port


def rigctld_command(cfg: RadioCatConfig, port: int, host: str = "127.0.0.1") -> list[str]:
    """Build the rigctld command line for ``cfg`` listening on ``host:port``."""
    if cfg.hamlib_model is None:
        raise ValueError("hamlib model is required for a managed rigctld")
    exe = shutil.which("rigctld") or "rigctld"
    argv = [exe, "-m", str(cfg.hamlib_model), "-T", host, "-t", str(port)]
    if cfg.serial_port:
        argv += ["-r", hamlib_serial_path(cfg.serial_port)]
    if cfg.baud:
        argv += ["-s", str(cfg.baud)]
    if cfg.civ_address:
        argv += ["-c", str(cfg.civ_address)]
    conf = {
        "timeout": cfg.timeout_ms,
        "retry": cfg.retry,
        "write_delay": cfg.write_delay_ms,
        "post_write_delay": cfg.post_write_delay_ms,
    }
    if cfg.data_bits:
        conf["data_bits"] = cfg.data_bits
    if cfg.stop_bits:
        conf["stop_bits"] = cfg.stop_bits
    if cfg.parity:
        conf["serial_parity"] = cfg.parity
    if cfg.handshake:
        conf["serial_handshake"] = cfg.handshake
    argv += ["-C", ",".join(f"{k}={v}" for k, v in conf.items())]
    return argv


class RigctldProcess:
    """A rigctld owned by SWL Notes: started on a free local port and stopped on exit."""

    def __init__(self, cfg: RadioCatConfig, host: str = "127.0.0.1") -> None:
        self.cfg = cfg
        self.host = host
        self.port: int | None = None
        self._proc: subprocess.Popen[bytes] | None = None

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, ready_timeout_s: float = 10.0) -> int:
        """Start rigctld and wait until it accepts connections. Returns the TCP port."""
        self.stop()
        self.port = free_tcp_port(self.host)
        argv = rigctld_command(self.cfg, self.port, self.host)
        self._proc = system.popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = time.monotonic() + ready_timeout_s
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                err = self._proc.stderr.read().decode(errors="replace") if self._proc.stderr else ""
                self._proc = None
                raise RuntimeError(f"rigctld exited: {err.strip() or 'no output'}")
            try:
                with socket.create_connection((self.host, self.port), timeout=0.2):
                    return self.port
            except OSError:
                time.sleep(0.1)
        self.stop()
        raise RuntimeError("rigctld did not start listening in time")

    def stop(self) -> None:
        if self._proc is None:
            return
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait()
        if self._proc.stderr:
            self._proc.stderr.close()
        self._proc = None

    def __enter__(self) -> RigctldProcess:
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()
