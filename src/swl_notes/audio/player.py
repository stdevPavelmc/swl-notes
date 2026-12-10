# SPDX-License-Identifier: GPL-3.0-or-later
"""Play a recording through the configured output device (IDEA.md §4.9)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer


def output_device(device_id: str | None):
    """The output whose id is ``device_id`` (from ⚙ → Audio), else the system default."""
    if device_id:
        for dev in QMediaDevices.audioOutputs():
            if bytes(dev.id()).decode(errors="replace") == device_id:
                return dev
    return QMediaDevices.defaultAudioOutput()


class AudioPlayer(QObject):
    """One recording at a time. Emits ``positionChanged(seconds)`` and ``stopped``."""

    positionChanged = Signal(float)
    started = Signal(str)
    stopped = Signal()
    error = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.output = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.output)
        self.path: Path | None = None
        self.player.positionChanged.connect(lambda ms: self.positionChanged.emit(ms / 1000))
        self.player.playbackStateChanged.connect(self._state_changed)
        self.player.errorOccurred.connect(lambda _e, text: self.error.emit(text))

    @property
    def playing(self) -> bool:
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def play(self, path: Path, device_id: str | None = None) -> None:
        self.stop()
        self.output.setDevice(output_device(device_id))
        self.path = Path(path)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.play()
        self.started.emit(str(path))

    def stop(self) -> None:
        if self.player.playbackState() != QMediaPlayer.PlaybackState.StoppedState:
            self.player.stop()

    def _state_changed(self, state) -> None:
        if state == QMediaPlayer.PlaybackState.StoppedState:
            self.path = None
            self.stopped.emit()
