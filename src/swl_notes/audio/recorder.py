# SPDX-License-Identifier: GPL-3.0-or-later
"""Record an audio input to mono FLAC, 24 kHz by default (IDEA.md §7.3).

Capture is done natively at the target rate when the device accepts it; for 24 kHz it can also
be captured at 48 kHz and decimated. Stereo-only devices are downmixed to mono.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QProcess, Signal
from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSource, QMediaDevices

from swl_notes.audio import TARGET_RATE
from swl_notes.audio.decimate import INPUT_RATE, Decimator2
from swl_notes.audio import pipewire
from swl_notes.audio.flac import FlacWriter

DEFAULT_MAX_SECONDS = 120
# Some inputs (seen on a laptop digital microphone through PipeWire's 24 kHz resampler) emit a
# full-scale pop during the first ~300 ms after opening. That start is discarded.
DEFAULT_SETTLE_MS = 350


@dataclass(frozen=True)
class CapturePlan:
    rate: int  # capture rate: the target (native) or 48000 (decimated 2:1 to 24 kHz)
    channels: int
    target: int = TARGET_RATE

    @property
    def decimated(self) -> bool:
        return self.rate != self.target


def _format(rate: int, channels: int) -> QAudioFormat:
    fmt = QAudioFormat()
    fmt.setSampleRate(rate)
    fmt.setChannelCount(channels)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    return fmt


def plan_capture(device: QAudioDevice, force_48k: bool = False, target: int = TARGET_RATE) -> CapturePlan:
    """Pick the capture format: the target rate if supported, else 48 kHz decimated (24 kHz target only)."""
    rates = [target]
    if target * 2 == INPUT_RATE:
        rates = [INPUT_RATE] if force_48k else [target, INPUT_RATE]
    for rate in rates:
        for channels in (1, 2):
            if device.isFormatSupported(_format(rate, channels)):
                return CapturePlan(rate, channels, target)
    raise RuntimeError(f"'{device.description()}' cannot record 16-bit audio at {target / 1000:g} kHz")


def input_devices() -> list[QAudioDevice]:
    return list(QMediaDevices.audioInputs())


def default_input() -> QAudioDevice:
    return QMediaDevices.defaultAudioInput()


class AudioRecorder(QObject):
    """Records one FLAC file. Emits ``progress(seconds)`` and ``finished(path, seconds)``."""

    progress = Signal(float)
    finished = Signal(str, float)
    error = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.plan: CapturePlan | None = None
        self.max_seconds: float = DEFAULT_MAX_SECONDS
        self._source: QAudioSource | None = None
        self._process: QProcess | None = None  # pw-record, for a program's output stream
        self._io = None
        self._writer: FlacWriter | None = None
        self._decimator: Decimator2 | None = None
        self._stopping = False
        self._settle_left = 0  # output samples still to discard

    @property
    def recording(self) -> bool:
        return self._source is not None or self._process is not None

    @property
    def writer(self) -> FlacWriter | None:
        return self._writer

    def start(
        self,
        path: str | Path,
        device: QAudioDevice | None = None,
        max_seconds: float = DEFAULT_MAX_SECONDS,
        force_48k: bool = False,
        settle_ms: int = DEFAULT_SETTLE_MS,
        target_rate: int = TARGET_RATE,
    ) -> CapturePlan:
        if self.recording:
            raise RuntimeError("already recording")
        if isinstance(device, pipewire.PipeWireStream):
            return self._start_stream(path, device, max_seconds, settle_ms, target_rate)
        device = device or default_input()
        if device.isNull():
            raise RuntimeError("no audio input device available")
        self.plan = plan_capture(device, force_48k, target_rate)
        self.max_seconds = max_seconds
        self._decimator = Decimator2() if self.plan.decimated else None
        self._settle_left = int(settle_ms * target_rate / 1000)
        self._writer = FlacWriter(path, target_rate)
        self._source = QAudioSource(device, _format(self.plan.rate, self.plan.channels), self)
        self._io = self._source.start()
        if self._io is None:
            self._cleanup()
            raise RuntimeError("could not open the audio input")
        self._io.readyRead.connect(self._on_ready_read)
        return self.plan

    def _start_stream(self, path, stream: pipewire.PipeWireStream, max_seconds: float, settle_ms: int,
                      target_rate: int) -> CapturePlan:
        """Record a program's output (GQRX) with pw-record: PipeWire delivers mono at the target rate."""
        if not pipewire.available():
            raise RuntimeError("pw-record (PipeWire) is not installed")
        if stream.node not in pipewire.playing_streams():
            raise RuntimeError(f"{stream.node} is not playing audio")
        self.plan = CapturePlan(target_rate, 1, target_rate)
        self.max_seconds = max_seconds
        self._decimator = None
        self._settle_left = int(settle_ms * target_rate / 1000)
        self._writer = FlacWriter(path, target_rate)
        argv = pipewire.record_argv(stream, target_rate)
        process = QProcess(self)
        process.setProgram(argv[0])
        process.setArguments(argv[1:])
        process.readyReadStandardOutput.connect(self._on_ready_read)
        process.errorOccurred.connect(self._process_error)
        process.finished.connect(self._process_finished)
        self._process = process
        process.start()
        if not process.waitForStarted(3000):
            self._cleanup()
            raise RuntimeError("could not start pw-record")
        return self.plan

    def _process_error(self, _error) -> None:
        if self._process is not None and not self._stopping:
            message = self._process.errorString()
            self.stop()
            self.error.emit(message)

    def _process_finished(self, *_args) -> None:
        if self._process is not None and not self._stopping:  # the stream went away (GQRX closed)
            self.stop()

    def _read_raw(self) -> bytes:
        if self._process is not None:
            return bytes(self._process.readAllStandardOutput().data())
        if self._io is not None:
            return bytes(self._io.readAll().data())
        return b""

    def _on_ready_read(self) -> None:
        if self._writer is None or self.plan is None:
            return
        raw = self._read_raw()
        if not raw:
            return
        samples = np.frombuffer(raw[: len(raw) - len(raw) % (2 * self.plan.channels)], dtype=np.int16)
        if self.plan.channels == 2:
            samples = samples.reshape(-1, 2).mean(axis=1).astype(np.int16)
        if self._decimator is not None:
            samples = self._decimator.process(samples)
        if self._settle_left:
            drop = min(self._settle_left, samples.size)
            samples = samples[drop:]
            self._settle_left -= drop
        remaining = int(self.max_seconds * self.plan.target) - self._writer.frames
        self._writer.write(samples[: max(remaining, 0)])
        self.progress.emit(self._writer.seconds)
        if remaining <= samples.size:
            self.stop()

    def stop(self) -> None:
        if not self.recording or self._stopping:
            return
        self._stopping = True
        try:
            self._on_ready_read()  # flush what is buffered
            assert self._writer is not None
            path, seconds = str(self._writer.path), self._writer.seconds
            self._cleanup()
        finally:
            self._stopping = False
        self.finished.emit(path, seconds)

    def _cleanup(self) -> None:
        if self._process is not None:
            process, self._process = self._process, None
            process.readyReadStandardOutput.disconnect(self._on_ready_read)
            process.errorOccurred.disconnect(self._process_error)
            process.finished.disconnect(self._process_finished)
            process.terminate()
            if not process.waitForFinished(1000):
                process.kill()
                process.waitForFinished(1000)
            process.deleteLater()
        if self._source is not None:
            self._source.stop()
            self._source.deleteLater()
        self._source = None
        self._io = None
        if self._writer is not None:
            self._writer.close()
