# SPDX-License-Identifier: GPL-3.0-or-later
"""S-meter helpers. hamlib's STRENGTH is in dB relative to S9; one S unit is 6 dB."""

from __future__ import annotations

S9_DB = 0
DB_PER_S_UNIT = 6


def s_units(db: float) -> float:
    """S units (fractional) for a level in dB relative to S9; capped below at S0."""
    return max(0.0, 9 + min(db, 0) / DB_PER_S_UNIT)


def format_s_meter(db: float) -> str:
    """Readable S-meter value: ``S7``, ``S9``, ``S9+20dB``."""
    if db > S9_DB:
        return f"S9+{round(db)}dB"
    return f"S{round(s_units(db))}"
