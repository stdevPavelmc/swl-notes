# SPDX-License-Identifier: GPL-3.0-or-later
"""Mapping between hamlib modes and the SWL Notes mode list (IDEA.md §7.2)."""

from __future__ import annotations

SWL_MODES = ("AM", "FM", "CW", "LSB", "USB")

_HAMLIB_TO_SWL = {
    "AM": "AM",
    "AMS": "AM",
    "SAM": "AM",
    "AMN": "AM",
    "FM": "FM",
    "FMN": "FM",
    "WFM": "FM",
    "WFM_ST": "FM",  # GQRX's stereo and OIRT broadcast FM
    "WFM_ST_OIRT": "FM",
    "PKTFM": "FM",
    "CW": "CW",
    "CWR": "CW",
    "CWU": "CW",  # GQRX
    "CWL": "CW",
    "LSB": "LSB",
    "PKTLSB": "LSB",
    "USB": "USB",
    "PKTUSB": "USB",
}


def normalize_mode(hamlib_mode: str) -> str:
    """Return the SWL Notes mode for a hamlib mode name; unknown modes are returned as-is."""
    name = hamlib_mode.strip().upper()
    return _HAMLIB_TO_SWL.get(name, name)
