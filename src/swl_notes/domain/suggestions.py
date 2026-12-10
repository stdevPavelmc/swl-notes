# SPDX-License-Identifier: GPL-3.0-or-later
"""Station, mode and language suggestions (IDEA.md §4.7)."""

from __future__ import annotations

from swl_notes.db.store import UNID, StationCandidate, Store
from swl_notes.domain.bands import band_for

# Initial language list; the UI shows these names translated. Free text is always allowed.
DEFAULT_LANGUAGES = (
    "Spanish", "English", "Portuguese", "French", "Arabic",
    "Chinese (Mandarin)", "Russian", "German", "Korean", "Japanese",
)


class Suggestions:
    def __init__(self, store: Store) -> None:
        self.store = store

    @property
    def tolerance_hz(self) -> int:
        return self.store.get_int_setting("station_tolerance_khz", 5) * 1000

    def station_for(self, freq_hz: int) -> str:
        """Automatic fill: most recent station within the tolerance, else ``UNID``."""
        return self.store.auto_station(freq_hz, self.tolerance_hz)

    def stations_near(self, freq_hz: int) -> list[StationCandidate]:
        """Drop-down list: identified stations within the tolerance, closest first, then newest."""
        return self.store.station_candidates(freq_hz, self.tolerance_hz)

    def mode_for(self, freq_hz: int) -> str | None:
        """Without CAT: the last mode used in this frequency's band."""
        return self.store.last_mode_for_band(band_for(freq_hz, self.store.itu_region).code)

    def languages(self, defaults: tuple[str, ...] = DEFAULT_LANGUAGES) -> list[str]:
        """Languages already used (most used first), then the remaining defaults in their order."""
        used = self.store.languages_by_use()
        return used + [lang for lang in defaults if lang not in used]


__all__ = ["DEFAULT_LANGUAGES", "UNID", "Suggestions"]
