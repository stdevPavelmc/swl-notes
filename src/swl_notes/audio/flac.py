# SPDX-License-Identifier: GPL-3.0-or-later
"""Streaming FLAC writer (mono, 16-bit): data reaches the disk as it is recorded."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile

from swl_notes import system
from swl_notes.audio import TARGET_RATE


class FlacWriter:
    def __init__(self, path: str | Path, rate: int = TARGET_RATE) -> None:
        self.path = Path(path)
        self.rate = rate
        self.frames = 0
        self.peak = 0
        self._sum_sq = 0.0
        self._file = soundfile.SoundFile(
            str(self.path), mode="w", samplerate=rate, channels=1, format="FLAC", subtype="PCM_16"
        )

    def write(self, samples: np.ndarray) -> None:
        data = np.asarray(samples, dtype=np.int16)
        if data.size == 0:
            return
        self._file.write(data)
        self.frames += data.size
        self.peak = max(self.peak, int(np.abs(data.astype(np.int32)).max()))
        self._sum_sq += float(np.square(data.astype(np.float64)).sum())

    @property
    def seconds(self) -> float:
        return self.frames / self.rate

    @property
    def peak_dbfs(self) -> float:
        return 20 * np.log10(self.peak / 32768) if self.peak else float("-inf")

    @property
    def rms_dbfs(self) -> float:
        if not self.frames or not self._sum_sq:
            return float("-inf")
        return 20 * np.log10(np.sqrt(self._sum_sq / self.frames) / 32768)

    def close(self) -> None:
        if not self._file.closed:
            self._file.close()


NORMALIZE_DBFS = -1.0  # peak level after normalization (0 dBFS = full scale)


def normalize_flac(path: str | Path, target_dbfs: float = NORMALIZE_DBFS) -> float | None:
    """Scale a finished recording so its peak sits at ``target_dbfs``.

    Rewrites the file in place (through a temporary file, then an atomic rename) and returns the
    gain applied in dB, or None for silence. Works both ways: quiet recordings are raised, a
    recording that touches full scale is lowered to the target.
    """
    path = Path(path)
    data, rate = soundfile.read(str(path), dtype="int16", always_2d=False)
    peak = int(np.abs(data.astype(np.int32)).max()) if data.size else 0
    if peak == 0:
        return None
    gain = (32768 * 10 ** (target_dbfs / 20)) / peak
    scaled = np.clip(np.round(data.astype(np.float64) * gain), -32768, 32767).astype(np.int16)
    tmp = path.with_name(path.name + ".tmp")
    soundfile.write(str(tmp), scaled, rate, format="FLAC", subtype="PCM_16")
    system.replace(tmp, path)
    return 20 * float(np.log10(gain))
