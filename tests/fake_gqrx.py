"""A fake GQRX remote control (TCP), replying like GQRX 2.x's remote_control.cpp.

Used instead of the real GQRX, which may be running and in use on 127.0.0.1:7356.
"""

from __future__ import annotations

import socket
import threading

MODES = ("OFF", "RAW", "AM", "AMS", "LSB", "USB", "CWL", "CWR", "CWU", "CW", "FM", "WFM", "WFM_ST", "WFM_ST_OIRT")


class FakeGqrx:
    def __init__(self) -> None:
        self.freq = 1_180_000
        self.mode = "AMS"
        self.passband = 10000
        self.dbfs = -56.9
        self.commands: list[str] = []
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(4)
        self.port = self._server.getsockname()[1]
        self._running = False

    def start(self) -> FakeGqrx:
        self._running = True
        threading.Thread(target=self._accept, daemon=True).start()
        return self

    def stop(self) -> None:
        self._running = False
        try:
            self._server.close()
        except OSError:
            pass

    def _accept(self) -> None:
        while self._running:
            try:
                conn, _ = self._server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def answer(self, line: str) -> str | None:
        parts = line.split()
        if not parts:
            return ""
        cmd = parts[0]
        self.commands.append(line)
        if cmd == "f":
            return f"{self.freq}\n"
        if cmd == "F" and len(parts) > 1:
            self.freq = int(float(parts[1]))
            return "RPRT 0\n"
        if cmd == "m":
            return f"{self.mode}\n{self.passband}\n"
        if cmd == "M" and len(parts) > 1:
            if parts[1] not in MODES:
                return "RPRT 1\n"
            self.mode = parts[1]
            if len(parts) > 2 and int(parts[2]):
                self.passband = int(parts[2])
            return "RPRT 0\n"
        if cmd == "l" and len(parts) > 1 and parts[1] == "?":
            return "SQL STRENGTH AF IFGR_GAIN RFGR_GAIN\n"
        if cmd == "l" and (len(parts) == 1 or parts[1].upper() == "STRENGTH"):
            return f"{self.dbfs:.1f}\n"
        if cmd == "_":
            return "Gqrx v2.12.1 (fake)\n"
        if cmd in ("q", "Q"):
            return None
        return "RPRT 1\n"  # unknown, including the extended "+f" and "\\get_level ?" of rigctld

    def _serve(self, conn: socket.socket) -> None:
        buf = b""
        with conn:
            while self._running:
                try:
                    chunk = conn.recv(1024)
                except OSError:
                    return
                if not chunk:
                    return
                buf += chunk
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    reply = self.answer(raw.decode().strip())
                    if reply is None:
                        return
                    if reply:
                        conn.sendall(reply.encode())
