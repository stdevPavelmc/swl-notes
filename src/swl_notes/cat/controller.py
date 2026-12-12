# SPDX-License-Identifier: GPL-3.0-or-later
"""Live CAT link for the main window (IDEA.md §7.2): polling, sending, reconnection.

All rigctld I/O runs in a worker thread so a slow or absent radio never freezes the interface.
The worker:

- starts its own rigctld (managed) or connects to an existing one (external);
- polls frequency and mode every ``poll_freq_ms`` and the S level every ``poll_level_ms``
  (if the radio reports STRENGTH), emitting only changes for frequency and mode;
- sends frequency changes after ``debounce_ms`` without new requests, and ignores the radio's
  readings meanwhile so the display does not jump back while the user turns the wheel;
- on errors reports ``error`` and retries with a growing pause (1 s … 10 s), restarting a managed
  rigctld that died.

Receive only: it never sends PTT or any transmit command (the client has none).
"""

from __future__ import annotations

import time

from PySide6.QtCore import QMetaObject, QObject, Qt, QThread, QTimer, Signal, Slot

from swl_notes.cat.client import RigctldClient, RigError
from swl_notes.cat.config import CatBackend, RadioCatConfig
from swl_notes.cat.gqrx import GqrxClient
from swl_notes.cat.managed import RigctldProcess
from swl_notes.cat.modes import normalize_mode

OFF, CONNECTING, CONNECTED, ERROR = "off", "connecting", "connected", "error"
RETRY_DELAYS_MS = (1000, 2000, 5000, 10000)
MAX_SOFT_FAILURES = 3  # consecutive rig errors (RPRT ≠ 0) before treating the link as broken


def hamlib_mode(mode: str) -> str:
    """Mode name to send with set_mode."""
    return mode.strip().upper()


def make_client(cfg: RadioCatConfig, host: str, port: int) -> RigctldClient | GqrxClient:
    """The client for the configured backend: GQRX's own protocol, or rigctld's."""
    if cfg.backend == CatBackend.GQRX:
        return GqrxClient(host, port, timeout_s=client_timeout_s(cfg), s9_dbfs=cfg.s9_dbfs)
    return RigctldClient(host, port, timeout_s=client_timeout_s(cfg))


def client_timeout_s(cfg: RadioCatConfig) -> float:
    """Socket timeout: rigctld itself may wait timeout × (retry + 1) for the radio."""
    if cfg.backend == CatBackend.MANAGED:
        return cfg.timeout_ms / 1000 * (cfg.retry + 1) + 1.0
    return max(0.2, cfg.timeout_ms / 1000)


class CatWorker(QObject):
    frequencyRead = Signal(int)
    modeRead = Signal(str)
    levelRead = Signal(float)
    stateChanged = Signal(str, str)  # state, detail
    strengthSupported = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self.cfg: RadioCatConfig | None = None
        self.client: RigctldClient | GqrxClient | None = None
        self.process: RigctldProcess | None = None
        self.state = OFF
        self._timers_ready = False
        self._pending_freq: int | None = None
        self._last_freq: int | None = None
        self._last_mode: str | None = None
        self._strength = False
        self._soft_failures = 0
        self._attempt = 0

    def _ensure_timers(self) -> None:
        # Created on first use, in the worker thread.
        if self._timers_ready:
            return
        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self._poll)
        self.level_timer = QTimer(self)
        self.level_timer.timeout.connect(self._poll_level)
        self.debounce_timer = QTimer(self)
        self.debounce_timer.setSingleShot(True)
        self.debounce_timer.timeout.connect(self._send_pending)
        self.retry_timer = QTimer(self)
        self.retry_timer.setSingleShot(True)
        self.retry_timer.timeout.connect(self._connect)
        self._timers_ready = True

    def _set_state(self, state: str, detail: str = "") -> None:
        self.state = state
        self.stateChanged.emit(state, detail)

    # -- lifecycle -------------------------------------------------------------
    @Slot(object)
    def start(self, cfg: RadioCatConfig) -> None:
        self._ensure_timers()
        self.stop()
        self.cfg = cfg
        self._attempt = 0
        self._connect()

    @Slot()
    def stop(self) -> None:
        if self._timers_ready:
            for timer in (self.poll_timer, self.level_timer, self.debounce_timer, self.retry_timer):
                timer.stop()
        self._disconnect()
        self.cfg = None
        if self.state != OFF:
            self._set_state(OFF)

    @Slot()
    def retry_now(self) -> None:
        if self.cfg is not None and self.state != CONNECTED:
            self.retry_timer.stop()
            self._attempt = 0
            self._connect()

    def _disconnect(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None
        if self.process is not None:
            self.process.stop()
            self.process = None
        self._pending_freq = self._last_freq = self._last_mode = None
        self._soft_failures = 0

    @Slot()
    def _connect(self) -> None:
        cfg = self.cfg
        if cfg is None:
            return
        self._disconnect()
        self._set_state(CONNECTING)
        try:
            host, port = cfg.host, cfg.port
            if cfg.backend == CatBackend.MANAGED:
                self.process = RigctldProcess(cfg)
                port = self.process.start()
                host = self.process.host
            self.client = make_client(cfg, host, port)
            self.client.connect()
            self._strength = cfg.poll_level_ms > 0 and self.client.supports_strength()
            self.client.get_freq()  # the radio answers, not only rigctld
        except (RigError, OSError, RuntimeError, ValueError) as exc:
            self._fail(str(exc))
            return
        self._attempt = 0
        self.strengthSupported.emit(self._strength)
        self._set_state(CONNECTED)  # before the first readings, so the window accepts them
        self._poll()
        if self.client is None:
            return
        self.poll_timer.start(max(50, cfg.poll_freq_ms))
        if self._strength:
            self.level_timer.start(max(50, cfg.poll_level_ms))

    def _fail(self, detail: str) -> None:
        for timer in (self.poll_timer, self.level_timer, self.debounce_timer):
            timer.stop()
        self._disconnect()
        self.strengthSupported.emit(False)
        self._set_state(ERROR, detail)
        if self.cfg is not None:
            delay = RETRY_DELAYS_MS[min(self._attempt, len(RETRY_DELAYS_MS) - 1)]
            self._attempt += 1
            self.retry_timer.start(delay)

    def _rig_error(self, exc: RigError) -> None:
        """Lost connection (or a dead managed rigctld) → reconnect; isolated rig errors are tolerated."""
        died = self.process is not None and not self.process.running
        if died or self.client is None or not self.client.connected:
            self._fail(str(exc))
            return
        self._soft_failures += 1
        if self._soft_failures >= MAX_SOFT_FAILURES:
            self._fail(str(exc))

    # -- polling ---------------------------------------------------------------
    def _read_freq_mode(self) -> None:
        assert self.client is not None
        if self._pending_freq is None:
            hz = self.client.get_freq()
            if hz != self._last_freq:
                self._last_freq = hz
                self.frequencyRead.emit(hz)
        mode = normalize_mode(self.client.get_mode().mode)
        if mode != self._last_mode:
            self._last_mode = mode
            self.modeRead.emit(mode)
        self._soft_failures = 0

    @Slot()
    def _poll(self) -> None:
        if self.client is None:
            return
        try:
            self._read_freq_mode()
        except RigError as exc:
            self._rig_error(exc)

    @Slot()
    def _poll_level(self) -> None:
        if self.client is None or not self._strength:
            return
        try:
            self.levelRead.emit(float(self.client.get_strength_db()))
        except RigError as exc:
            self._rig_error(exc)

    # -- sending ---------------------------------------------------------------
    @Slot(int)
    def request_frequency(self, hz: int) -> None:
        """Send after ``debounce_ms`` without newer requests (the user may still be turning the wheel)."""
        if self.client is None or self.cfg is None:
            return
        self._pending_freq = hz
        self.debounce_timer.start(max(0, self.cfg.debounce_ms))

    @Slot()
    def _send_pending(self) -> None:
        hz, self._pending_freq = self._pending_freq, None
        if hz is None or self.client is None:
            return
        try:
            self.client.set_freq(hz)
            self._last_freq = hz
        except RigError as exc:
            self._rig_error(exc)

    @Slot(str)
    def request_mode(self, mode: str) -> None:
        if self.client is None or not mode or mode == self._last_mode:
            return
        try:
            self.client.set_mode(hamlib_mode(mode), 0)  # 0 = the radio's default passband
            self._last_mode = normalize_mode(mode)
        except RigError as exc:
            self._rig_error(exc)

    @Slot(int, str)
    def tune(self, hz: int, mode: str) -> None:
        """Tune at once (loading a listening): frequency and, if given, mode."""
        if self.client is None:
            return
        if self.cfg is not None:
            self.debounce_timer.stop()
        self._pending_freq = None
        try:
            self.client.set_freq(hz)
            self._last_freq = hz
        except RigError as exc:
            self._rig_error(exc)
            return
        if mode:
            self.request_mode(mode)


class CatController(QObject):
    """GUI-side handle: owns the worker thread and forwards calls as queued signals."""

    frequencyRead = Signal(int)
    modeRead = Signal(str)
    levelRead = Signal(float)
    stateChanged = Signal(str, str)
    strengthSupported = Signal(bool)

    _start = Signal(object)
    _stop = Signal()
    _retry = Signal()
    _frequency = Signal(int)
    _mode = Signal(str)
    _tune = Signal(int, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.state = OFF
        self.detail = ""
        self.cfg: RadioCatConfig | None = None
        self.strength = False
        self.last_user_edit = 0.0
        self.thread = QThread()
        self.thread.setObjectName("swl-notes-cat")
        self.worker = CatWorker()
        self.worker.moveToThread(self.thread)
        self._start.connect(self.worker.start)
        self._stop.connect(self.worker.stop)
        self._retry.connect(self.worker.retry_now)
        self._frequency.connect(self.worker.request_frequency)
        self._mode.connect(self.worker.request_mode)
        self._tune.connect(self.worker.tune)
        self.worker.frequencyRead.connect(self._on_frequency)
        self.worker.modeRead.connect(self.modeRead)
        self.worker.levelRead.connect(self.levelRead)
        self.worker.stateChanged.connect(self._on_state)
        self.worker.strengthSupported.connect(self._on_strength)
        self.thread.start()

    @property
    def connected(self) -> bool:
        return self.state == CONNECTED

    def start(self, cfg: RadioCatConfig) -> None:
        self.cfg = cfg
        self._start.emit(cfg)

    def stop(self) -> None:
        self.cfg = None
        self._stop.emit()

    def retry(self) -> None:
        self._retry.emit()

    def request_frequency(self, hz: int) -> None:
        self.last_user_edit = time.monotonic()
        self._frequency.emit(hz)

    def request_mode(self, mode: str) -> None:
        self._mode.emit(mode)

    def tune(self, hz: int, mode: str = "") -> None:
        self.last_user_edit = time.monotonic()
        self._tune.emit(hz, mode or "")

    def _on_frequency(self, hz: int) -> None:
        # A reading that left the radio before our last change reached it would make the display
        # jump back: ignore readings for a short while after the user changed the frequency.
        guard = 0.1
        if self.cfg is not None:
            guard += (self.cfg.debounce_ms + self.cfg.poll_freq_ms) / 1000
        if time.monotonic() - self.last_user_edit < guard:
            return
        self.frequencyRead.emit(hz)

    def _on_state(self, state: str, detail: str) -> None:
        self.state, self.detail = state, detail
        self.stateChanged.emit(state, detail)

    def _on_strength(self, supported: bool) -> None:
        self.strength = supported
        self.strengthSupported.emit(supported)

    def shutdown(self) -> None:
        """Stop polling, close the link (and a managed rigctld) and end the thread."""
        if not self.thread.isRunning():
            return
        self.cfg = None
        QMetaObject.invokeMethod(self.worker, "stop", Qt.ConnectionType.BlockingQueuedConnection)
        self.thread.quit()
        if not self.thread.wait(15000):
            self.thread.terminate()
            self.thread.wait()
