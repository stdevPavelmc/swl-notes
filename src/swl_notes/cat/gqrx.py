# SPDX-License-Identifier: GPL-3.0-or-later
"""Client for GQRX's remote control (IDEA.md §7.2): plain TCP, on Linux and Windows.

GQRX does not use hamlib: it answers a small copy of rigctld's *plain* protocol on TCP 7356
(Tools → Remote control). Differences that matter here:

- no extended ``+`` replies: a "get" answers its value lines, a "set" answers ``RPRT n``;
- no ``\\get_level ?`` / ``\\get_info``: ``l ?`` lists levels and ``_`` identifies it;
- ``l STRENGTH`` is in **dBFS**, not dB relative to S9: an "S9 = … dBFS" calibration turns it
  into S units for the meter;
- its own mode names (``AMS``, ``WFM_ST``, ``CWU``…), mapped in ``cat.modes``.

Same receive-only API as :class:`RigctldClient`; GQRX has no transmit command at all.
"""

from __future__ import annotations

import socket
import threading
import time

from swl_notes.cat.client import ModeInfo, RigError
from swl_notes.cat.modes import normalize_mode

DEFAULT_PORT = 7356
DEFAULT_S9_DBFS = -73.0
# What SWL Notes sends for each of its modes (GQRX's FM is narrow FM).
TO_GQRX = {"AM": "AM", "FM": "FM", "CW": "CW", "LSB": "LSB", "USB": "USB"}


class GqrxClient:
    def __init__(self, host: str = "127.0.0.1", port: int = DEFAULT_PORT, timeout_s: float = 1.0,
                 s9_dbfs: float = DEFAULT_S9_DBFS) -> None:
        self.host = host
        self.port = port
        self.timeout_s = timeout_s
        self.s9_dbfs = s9_dbfs
        self._sock: socket.socket | None = None
        self._buf = b""
        self._lock = threading.Lock()
        self.last_latency_ms: float = 0.0

    # -- connection ---------------------------------------------------------
    def connect(self) -> None:
        with self._lock:
            self._close_locked()
            try:
                self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout_s)
            except OSError as exc:
                raise RigError(f"cannot connect to GQRX at {self.host}:{self.port}: {exc} "
                               "(is Tools → Remote control on?)") from exc
            self._sock.settimeout(self.timeout_s)
            self._buf = b""

    def close(self) -> None:
        with self._lock:
            if self._sock is not None:
                try:
                    self._sock.sendall(b"q\n")
                except OSError:
                    pass
            self._close_locked()

    def _close_locked(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None
                self._buf = b""

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def __enter__(self) -> GqrxClient:
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- low level ----------------------------------------------------------
    def _readline(self) -> str:
        assert self._sock is not None
        while b"\n" not in self._buf:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise RigError("GQRX closed the connection")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return line.decode("utf-8", "replace").strip()

    def command(self, cmd: str, lines: int = 1) -> list[str]:
        """Send one command and read ``lines`` answer lines; ``RPRT n`` ends it early."""
        if "\n" in cmd:
            raise ValueError("command must be a single line")
        with self._lock:
            if self._sock is None:
                raise RigError("not connected")
            start = time.perf_counter()
            try:
                self._sock.sendall(f"{cmd}\n".encode())
                out: list[str] = []
                while len(out) < lines:
                    line = self._readline()
                    if line.startswith("RPRT "):
                        code = int(line[5:].strip() or 0)
                        if code != 0:
                            raise RigError(f"GQRX error {code} for '{cmd}'", code)
                        break
                    out.append(line)
            except (OSError, ValueError) as exc:
                self._close_locked()
                raise RigError(f"GQRX I/O error: {exc}") from exc
            self.last_latency_ms = (time.perf_counter() - start) * 1000
        return out

    def _set(self, cmd: str) -> None:
        answer = self.command(cmd)
        if answer:  # a "set" answers only RPRT 0, which command() consumed
            raise RigError(f"unexpected GQRX answer to '{cmd}': {answer!r}")

    @staticmethod
    def _first(lines: list[str], cmd: str) -> str:
        if not lines:
            raise RigError(f"no answer from GQRX to '{cmd}'")
        return lines[0]

    # -- receive-only API ---------------------------------------------------
    def get_freq(self) -> int:
        return int(float(self._first(self.command("f"), "f")))

    def set_freq(self, hz: int) -> None:
        if hz <= 0:
            raise ValueError("frequency must be positive")
        self._set(f"F {int(hz)}")

    def get_mode(self) -> ModeInfo:
        lines = self.command("m", lines=2)
        raw = self._first(lines, "m")
        passband = int(float(lines[1])) if len(lines) > 1 and lines[1] else 0
        return ModeInfo(raw=raw, passband_hz=passband, mode=normalize_mode(raw))

    def set_mode(self, mode: str, passband_hz: int = 0) -> None:
        """Set the mode; passband 0 keeps GQRX's current filter width."""
        name = TO_GQRX.get(normalize_mode(mode), mode.strip().upper())
        self._set(f"M {name} {int(passband_hz)}" if passband_hz else f"M {name}")

    def get_dbfs(self) -> float:
        return float(self._first(self.command("l STRENGTH"), "l STRENGTH"))

    def get_strength_db(self) -> float:
        """Level in dB relative to S9, through the "S9 = … dBFS" calibration."""
        return self.get_dbfs() - self.s9_dbfs

    def supported_get_levels(self) -> set[str]:
        return set(self._first(self.command("l ?"), "l ?").split())

    def supports_strength(self) -> bool:
        return "STRENGTH" in self.supported_get_levels()

    def get_info(self) -> str:
        try:
            return self._first(self.command("_"), "_")
        except RigError:
            return ""
