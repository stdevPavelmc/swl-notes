# SPDX-License-Identifier: GPL-3.0-or-later
"""A small Yaesu FT-991A CAT emulator on a pseudo-terminal.

hamlib's rigctld (model 1035) can open the pty slave as if it were the radio's serial port,
which lets the managed-rigctld path be tested without the real radio. Only the receive-side
commands SWL Notes needs are implemented; anything else answers ``?;`` and is logged.
Transmit commands (TX, MX, KY, …) are recorded in ``tx_attempts`` so tests can assert none came.
"""

from __future__ import annotations

import os
import select
import threading
import tty

# newcat mode codes for the FT-991 (MD0x)
MODE_CODES = {"1": "LSB", "2": "USB", "3": "CW", "4": "FM", "5": "AM", "6": "RTTYL",
              "7": "CWR", "8": "PKTLSB", "9": "RTTYU", "A": "PKTFM", "B": "FMN", "C": "PKTUSB", "D": "AMN"}
TX_PREFIXES = ("TX1", "TX2", "MX1", "KY", "AC")


class FakeFT991:
    def __init__(self) -> None:
        self.freq_a = 11_930_000
        self.freq_b = 7_100_000
        self.mode = "5"  # AM
        self.smeter = 160  # raw 0..255 (~S9+10)
        self.unknown: list[str] = []
        self.tx_attempts: list[str] = []
        self.commands: list[str] = []
        self._master, self._slave = os.openpty()
        tty.setraw(self._slave)
        self.port = os.ttyname(self._slave)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> FakeFT991:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        for fd in (self._master, self._slave):
            try:
                os.close(fd)
            except OSError:
                pass

    def __enter__(self) -> FakeFT991:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    # -- protocol -----------------------------------------------------------
    def _run(self) -> None:
        buf = b""
        while not self._stop.is_set():
            ready, _, _ = select.select([self._master], [], [], 0.1)
            if not ready:
                continue
            try:
                chunk = os.read(self._master, 1024)
            except OSError:
                return
            buf += chunk
            while b";" in buf:
                raw, buf = buf.split(b";", 1)
                reply = self.handle(raw.decode("ascii", "replace").strip())
                if reply:
                    os.write(self._master, reply.encode())

    def _if(self) -> str:
        # IF + mem ch(3) + VFO-A(9) + clarifier(+0000) + RX clar + TX clar + mode + VFO/mem + CTCSS + 00 + shift
        return f"IF001{self.freq_a:09d}+000000{self.mode}00000;"

    def handle(self, cmd: str) -> str:
        if not cmd:
            return ""
        self.commands.append(cmd)
        if cmd.startswith(TX_PREFIXES):
            self.tx_attempts.append(cmd)
            return "?;"
        if cmd == "ID":
            return "ID0670;"
        if cmd == "FA":
            return f"FA{self.freq_a:09d};"
        if cmd.startswith("FA") and cmd[2:].isdigit():
            self.freq_a = int(cmd[2:])
            return ""
        if cmd == "FB":
            return f"FB{self.freq_b:09d};"
        if cmd.startswith("FB") and cmd[2:].isdigit():
            self.freq_b = int(cmd[2:])
            return ""
        if cmd == "MD0":
            return f"MD0{self.mode};"
        if cmd.startswith("MD0") and len(cmd) == 4:
            self.mode = cmd[3]
            return ""
        if cmd == "SM0":
            return f"SM0{self.smeter:03d};"
        if cmd == "IF":
            return self._if()
        if cmd == "TX":
            return "TX0;"
        simple = {"AI": "AI0;", "PS": "PS1;", "VS": "VS0;", "FT": "FT0;", "FR": "FR0;", "ST": "ST0;",
                  "SH0": "SH016;", "NA0": "NA00;", "RA0": "RA00;", "PA0": "PA00;", "OI": None}
        if cmd in simple and simple[cmd]:
            return simple[cmd]
        if cmd[:2] in ("AI", "SH", "NA", "VS", "FT", "FR", "ST") and len(cmd) > 2:
            return ""  # setters: accepted silently
        self.unknown.append(cmd)
        return "?;"

    @property
    def mode_name(self) -> str:
        return MODE_CODES.get(self.mode, self.mode)
