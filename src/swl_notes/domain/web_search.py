# SPDX-License-Identifier: GPL-3.0-or-later
"""*Search for it* (IDEA.md §4.3): a web search for what is on the tuned frequency.

``820 kHz``, English, AM, MW → ``radio station on 820 khz in English MW``.
"""

from __future__ import annotations

from urllib.parse import urlencode

from swl_notes.domain.bands import AMATEUR, Band
from swl_notes.domain.formats import format_khz

SEARCH_URL = "https://www.google.com/search?"
PLAIN_MODES = ("", "AM")  # broadcast AM goes without saying


def search_text(freq_hz: int, band: Band | None, mode: str = "", language: str = "") -> str:
    """``radio station on <kHz> khz [in <Language>] [<band>] [<mode>]``; AM is left out."""
    parts = ["radio station on", f"{format_khz(freq_hz)} khz"]
    language = " ".join(language.replace("?", " ").split())
    if language:
        parts.append(f"in {language[0].upper()}{language[1:]}")
    if band is not None:
        parts.append(f"{band.label} ham" if band.service == AMATEUR else band.label)
    mode = mode.strip().upper()
    if mode not in PLAIN_MODES:
        parts.append(mode)
    return " ".join(parts)


def search_url(text: str) -> str:
    return SEARCH_URL + urlencode({"q": text})
