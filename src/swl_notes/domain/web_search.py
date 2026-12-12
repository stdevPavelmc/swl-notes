# SPDX-License-Identifier: GPL-3.0-or-later
"""*Search for it* (IDEA.md §4.3): a web search for what is on the tuned frequency.

``820 kHz``, English, AM, MW, at night in Camagüey →
``radio station on 820 khz in English MW heard at night from Camagüey, Cuba``.
"""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlencode

from swl_notes.domain.bands import AMATEUR, Band
from swl_notes.domain.formats import format_khz

SEARCH_URL = "https://www.google.com/search?"
PLAIN_MODES = ("", "AM")  # broadcast AM goes without saying
DAY_HOURS = (6, 18)  # approximate: day from 06:00 to 18:00 local (solar) time
GRID = re.compile(r"[A-R]{2}[0-9]{2}([A-X]{2})?", re.IGNORECASE)


def grid_longitude(grid: str) -> float | None:
    """Longitude of the centre of a Maidenhead square (``FL11`` → −77°), None if it is not one."""
    grid = grid.strip()
    if not GRID.fullmatch(grid):
        return None
    lon = (ord(grid[0].upper()) - 65) * 20 - 180 + int(grid[2]) * 2
    if len(grid) >= 6:
        return lon + (ord(grid[4].upper()) - 65) * 5 / 60 + 2.5 / 60
    return lon + 1.0


def day_or_night(now_utc: datetime, longitude: float | None = None, local: datetime | None = None) -> str:
    """``day`` or ``night`` at the listener: the solar time of the grid's longitude, else the
    computer's local time. Approximate on purpose: 06–18 h is day."""
    if longitude is not None:
        hour = (now_utc.hour + now_utc.minute / 60 + longitude / 15) % 24
    else:
        when = local or now_utc.astimezone()
        hour = when.hour + when.minute / 60
    return "day" if DAY_HOURS[0] <= hour < DAY_HOURS[1] else "night"


def place_of(city: str, country: str) -> str:
    return ", ".join(p.strip() for p in (city, country) if p and p.strip())


def search_text(freq_hz: int, band: Band | None, mode: str = "", language: str = "", period: str = "",
                place: str = "") -> str:
    """``radio station on <kHz> khz [in <Language>] [<band>] [<mode>] [heard during the day | at night]
    [from <city, country>]``; AM is left out."""
    parts = ["radio station on", f"{format_khz(freq_hz)} khz"]
    language = " ".join(language.replace("?", " ").split())
    if language:
        parts.append(f"in {language[0].upper()}{language[1:]}")
    if band is not None:
        parts.append(f"{band.label} ham" if band.service == AMATEUR else band.label)
    mode = mode.strip().upper()
    if mode not in PLAIN_MODES:
        parts.append(mode)
    if period or place:
        parts.append("heard")
    if period:
        parts.append("during the day" if period == "day" else "at night")
    if place:
        parts.append(f"from {place}")
    return " ".join(parts)


def search_url(text: str) -> str:
    return SEARCH_URL + urlencode({"q": text})
