# SPDX-License-Identifier: GPL-3.0-or-later
"""Streaming 2:1 decimator (48 kHz -> 24 kHz) with a windowed-sinc FIR low-pass filter.

Passband up to ~10 kHz (well above the useful audio of a shortwave receiver), stopband
from 12 kHz (the new Nyquist frequency) so nothing aliases into the recording.
"""

from __future__ import annotations

import numpy as np

TAPS = 159
CUTOFF_HZ = 11_000
INPUT_RATE = 48_000


def lowpass_taps(num_taps: int = TAPS, cutoff_hz: float = CUTOFF_HZ, rate: float = INPUT_RATE) -> np.ndarray:
    """Blackman-windowed sinc low-pass filter with unity DC gain."""
    n = np.arange(num_taps) - (num_taps - 1) / 2
    fc = cutoff_hz / rate
    taps = 2 * fc * np.sinc(2 * fc * n) * np.blackman(num_taps)
    return taps / taps.sum()


class Decimator2:
    """Filter and keep every second sample, preserving state across chunks.

    Feeding the signal in chunks of any size gives exactly the same output as feeding it at once.
    """

    def __init__(self, taps: np.ndarray | None = None) -> None:
        self.taps = lowpass_taps() if taps is None else taps
        self._history = np.zeros(len(self.taps) - 1)
        self._phase = 0  # index, within the next chunk, of the next sample to keep

    def process(self, samples: np.ndarray) -> np.ndarray:
        """Decimate int16 (or float) mono samples; returns int16."""
        x = np.asarray(samples, dtype=np.float64)
        if x.size == 0:
            return np.zeros(0, dtype=np.int16)
        buf = np.concatenate([self._history, x])
        filtered = np.convolve(buf, self.taps, mode="valid")  # one output per input sample
        out = filtered[self._phase :: 2]
        self._phase = (self._phase - x.size) % 2
        self._history = buf[-(len(self.taps) - 1) :]
        return np.clip(np.rint(out), -32768, 32767).astype(np.int16)
