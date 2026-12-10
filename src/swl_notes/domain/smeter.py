# SPDX-License-Identifier: GPL-3.0-or-later
"""S-meter statistics over a sliding 60 s window and the suggested SINPO S digit (IDEA.md §4.6).

Levels are in dB relative to S9 (hamlib STRENGTH): S9 = 0 dB, one S unit = 6 dB.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

WINDOW_S = 60.0


@dataclass(frozen=True)
class Levels:
    now: float
    avg: float
    min: float
    peak: float


class SMeterStats:
    def __init__(self, window_s: float = WINDOW_S) -> None:
        self.window_s = window_s
        self._samples: deque[tuple[float, float]] = deque()  # (monotonic seconds, dB)

    def reset(self) -> None:
        """Start over (the average restarts when the frequency changes)."""
        self._samples.clear()

    def add(self, db: float, t: float) -> None:
        self._samples.append((t, float(db)))
        while self._samples and t - self._samples[0][0] > self.window_s:
            self._samples.popleft()

    @property
    def empty(self) -> bool:
        return not self._samples

    def levels(self) -> Levels | None:
        if not self._samples:
            return None
        values = [db for _, db in self._samples]
        return Levels(now=values[-1], avg=sum(values) / len(values), min=min(values), peak=max(values))


def suggested_sinpo_s(avg_db: float) -> int:
    """S digit of SINPO from the 60 s average: ≥S9+10 → 5, S8–S9 → 4, S6–S7 → 3, S4–S5 → 2, ≤S3 → 1."""
    if avg_db >= 10:
        return 5
    s_units = 9 + avg_db / 6  # 0 dB = S9
    if s_units >= 7.5:  # rounds to S8 or more (S9+1…+9 included)
        return 4
    if s_units >= 5.5:
        return 3
    if s_units >= 3.5:
        return 2
    return 1
