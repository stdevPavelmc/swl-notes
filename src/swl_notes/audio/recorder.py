# SPDX-License-Identifier: GPL-3.0-or-later
"""Record an audio input to FLAC at 24 kHz mono (IDEA.md §7.3).

Capture is done natively at 24 kHz when the device accepts it; otherwise at 48 kHz and
decimated to 24 kHz. Stereo-only devices are downmixed to mono.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QAudioDevice, QAudioFormat, QAudioSource, QMediaDevices

from swl_notes.audio import TARGET_RATE
from swl_notes.audio.decimate import INPUT_RATE, Decimator2
from swl_notes.audio.flac import FlacWriter

DEFAULT_MAX_SECONDS = 120
# Some inputs (seen on a laptop digital microphone through PipeWire's 24 kHz resampler) emit a
# full-scale pop during the first ~300 ms after opening. That start is discarded.
DEFAULT_SETTLE_MS = 350


@dataclass(frozen=True)
class CapturePlan:
    rate: int  # capture rate: 24000 (native) or 48000 (decimated)
    channels: int

    @property
    def decimated(self) -> bool:
        return self.rate != TARGET_RATE


def _format(rate: int, channels: int) -> QAudioFormat:
    fmt = QAudioFormat()
    fmt.setSampleRate(rate)
    fmt.setChannelCount(channels)
    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    return fmt


def plan_capture(device: QAudioDevice, force_48k: bool = False) -> CapturePlan:
    """Pick the capture format: 24 kHz if supported, else 48 kHz; mono if supported, else stereo."""
    rates = [INPUT_RATE] if force_48k else [TARGET_RATE, INPUT_RATE]
    for rate in rates:
        for channels in (1, 2):
            if device.isFormatSupported(_format(rate, channels)):
                return CapturePlan(rate, channels)
    raise RuntimeError(f"'{device.description()}' supports neither 24 kHz nor 48 kHz 16-bit capture")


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
        self._io = None
        self._writer: FlacWriter | None = None
        self._decimator: Decimator2 | None = None
        self._stopping = False
        self._settle_left = 0  # output samples still to discard

    @property
    def recording(self) -> bool:
        return self._source is not None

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
    ) -> CapturePlan:
        if self.recording:
            raise RuntimeError("already recording")
        device = device or default_input()
        if device.isNull():
            raise RuntimeError("no audio input device available")
        self.plan = plan_capture(device, force_48k)
        self.max_seconds = max_seconds
        self._decimator = Decimator2() if self.plan.decimated else None
        self._settle_left = int(settle_ms * TARGET_RATE / 1000)
        self._writer = FlacWriter(path)
        self._source = QAudioSource(device, _format(self.plan.rate, self.plan.channels), self)
        self._io = self._source.start()
        if self._io is None:
            self._cleanup()
            raise RuntimeError("could not open the audio input")
        self._io.readyRead.connect(self._on_ready_read)
        return self.plan

    def _on_ready_read(self) -> None:
        if self._io is None or self._writer is None or self.plan is None:
            return
        raw = bytes(self._io.readAll().data())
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
        remaining = int(self.max_seconds * TARGET_RATE) - self._writer.frames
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
        if self._source is not None:
            self._source.stop()
            self._source.deleteLater()
        self._source = None
        self._io = None
        if self._writer is not None:
            self._writer.close()
