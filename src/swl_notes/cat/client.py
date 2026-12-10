# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal, thread-safe rigctld client using the extended response protocol.

Every command is sent with a ``+`` prefix, so rigctld answers with a header line
(``get_freq:``), zero or more value lines and a final ``RPRT <code>`` line. That
terminator makes responses unambiguous, including multi-line ones.

By design this client has **no transmit commands**: SWL Notes is a receive-only
logbook and never keys the radio (no PTT, no CW, no voice memories).
"""

from __future__ import annotations

import socket
import threading
import time
from dataclasses import dataclass

from swl_notes.cat.modes import normalize_mode


class RigError(Exception):
    """rigctld answered with a non-zero RPRT code, or the connection failed."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ModeInfo:
    raw: str  # hamlib mode name, e.g. "PKTUSB"
    passband_hz: int
    mode: str  # normalized SWL Notes mode, e.g. "USB"


class RigctldClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 4532, timeout_s: float = 1.0) -> None:
        self.host = host
        self.port = port
        self.timeout_s = timeout_s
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
                raise RigError(f"cannot connect to rigctld at {self.host}:{self.port}: {exc}") from exc
            self._sock.settimeout(self.timeout_s)
            self._buf = b""

    def close(self) -> None:
        with self._lock:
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

    def __enter__(self) -> RigctldClient:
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
                raise RigError("rigctld closed the connection")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return line.decode("utf-8", "replace")

    def command(self, cmd: str) -> list[str]:
        """Send one command and return the value lines (header and RPRT stripped)."""
        if "\n" in cmd:
            raise ValueError("command must be a single line")
        with self._lock:
            if self._sock is None:
                raise RigError("not connected")
            start = time.perf_counter()
            try:
                self._sock.sendall(f"+{cmd}\n".encode())
                lines: list[str] = []
                while True:
                    line = self._readline()
                    if line.startswith("RPRT "):
                        code = int(line[5:].strip() or 0)
                        break
                    lines.append(line)
            except (OSError, ValueError) as exc:
                self._close_locked()
                raise RigError(f"rigctld I/O error: {exc}") from exc
            self.last_latency_ms = (time.perf_counter() - start) * 1000
        if code != 0:
            raise RigError(f"rigctld error {code} for '{cmd}'", code)
        # First line echoes the command name ("get_freq:" / "set_freq: 5024800").
        return [ln for ln in lines[1:] if ln.strip()]

    @staticmethod
    def _value(lines: list[str], key: str | None = None) -> str:
        for line in lines:
            if key is None:
                return line.split(":", 1)[-1].strip() if ":" in line else line.strip()
            if line.startswith(f"{key}:"):
                return line.split(":", 1)[1].strip()
        raise RigError(f"unexpected rigctld response: {lines!r}")

    # -- receive-only API ---------------------------------------------------
    def get_freq(self) -> int:
        return int(float(self._value(self.command("f"), "Frequency")))

    def set_freq(self, hz: int) -> None:
        if hz <= 0:
            raise ValueError("frequency must be positive")
        self.command(f"F {int(hz)}")

    def get_mode(self) -> ModeInfo:
        lines = self.command("m")
        raw = self._value(lines, "Mode")
        passband = int(self._value(lines, "Passband") or 0)
        return ModeInfo(raw=raw, passband_hz=passband, mode=normalize_mode(raw))

    def set_mode(self, mode: str, passband_hz: int = 0) -> None:
        """Set the mode; passband 0 keeps the radio's default width for that mode."""
        self.command(f"M {mode} {int(passband_hz)}")

    def get_strength_db(self) -> int:
        """Signal strength in dB relative to S9 (hamlib STRENGTH level)."""
        return int(float(self._value(self.command("l STRENGTH"))))

    def supported_get_levels(self) -> set[str]:
        lines = self.command("\\get_level ?")
        return {tok for line in lines for tok in line.split()}

    def supports_strength(self) -> bool:
        return "STRENGTH" in self.supported_get_levels()

    def get_info(self) -> str:
        try:
            return self._value(self.command("\\get_info"), "Info")
        except RigError:
            return ""
