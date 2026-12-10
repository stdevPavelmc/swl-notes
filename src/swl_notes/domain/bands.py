# SPDX-License-Identifier: GPL-3.0-or-later
"""Band plan (IDEA.md §5.2): broadcast bands first, then amateur bands, then utility.

Band edges depend on the listener's ITU region (1, 2 or 3). The extra "extended" plan uses,
for every band, the widest edges found in any region, so a band is recognized whatever the
region; it may include frequencies that are not part of that band in a given region.

Broadcast edges follow the ITU Radio Regulations (Article 5); amateur edges follow the IARU
band plans of each region. Where a broadcast and an amateur band overlap, broadcast wins
(e.g. 7250 kHz is 41m in Region 1 and 40m in Region 2).

The band is stored as its ``code``; ``label`` is what the tree shows. Amateur codes carry a
``-ham`` suffix because some names exist in both plans (60m, 15m).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

BROADCAST = "broadcast"
AMATEUR = "amateur"
UTILITY = "utility"

REGION_1 = "1"
REGION_2 = "2"
REGION_3 = "3"
EXTENDED = "extended"
REGIONS = (REGION_1, REGION_2, REGION_3, EXTENDED)
DEFAULT_REGION = EXTENDED

_ALL = (REGION_1, REGION_2, REGION_3)


@dataclass(frozen=True)
class Band:
    code: str
    label: str
    service: str
    low_hz: int
    high_hz: int  # inclusive

    def contains(self, freq_hz: int) -> bool:
        return self.low_hz <= freq_hz <= self.high_hz


def _same(low: float, high: float) -> dict[str, tuple[float, float]]:
    return {r: (low, high) for r in _ALL}


# Edges in kHz per region; a band missing from a region does not exist there.
BROADCAST_PLAN: tuple[tuple[str, dict[str, tuple[float, float]]], ...] = (
    ("LW", {REGION_1: (148.5, 283.5)}),
    ("MW", {REGION_1: (526.5, 1606.5), REGION_2: (525, 1705), REGION_3: (526.5, 1606.5)}),
    ("120m", {REGION_1: (2300, 2498), REGION_2: (2300, 2495), REGION_3: (2300, 2498)}),
    ("90m", _same(3200, 3400)),
    ("75m", {REGION_1: (3950, 4000), REGION_3: (3900, 4000)}),  # amateur 80m in Region 2
    ("60m", _same(4750, 5060)),
    ("49m", _same(5900, 6200)),
    ("41m", {REGION_1: (7200, 7450), REGION_2: (7300, 7400), REGION_3: (7200, 7450)}),
    ("31m", _same(9400, 9900)),
    ("25m", _same(11600, 12100)),
    ("22m", _same(13570, 13870)),
    ("19m", _same(15100, 15800)),
    ("16m", _same(17480, 17900)),
    ("15m", _same(18900, 19020)),
    ("13m", _same(21450, 21850)),
    ("11m", _same(25670, 26100)),
    ("FM", {REGION_1: (87_500, 108_000), REGION_2: (88_000, 108_000), REGION_3: (76_000, 108_000)}),
)

AMATEUR_PLAN: tuple[tuple[str, dict[str, tuple[float, float]]], ...] = (
    ("160m", {REGION_1: (1810, 2000), REGION_2: (1800, 2000), REGION_3: (1800, 2000)}),
    ("80m", {REGION_1: (3500, 3800), REGION_2: (3500, 4000), REGION_3: (3500, 3900)}),
    ("60m", {REGION_1: (5351.5, 5366.5), REGION_2: (5330, 5410), REGION_3: (5351.5, 5366.5)}),
    ("40m", {REGION_1: (7000, 7200), REGION_2: (7000, 7300), REGION_3: (7000, 7200)}),
    ("30m", _same(10100, 10150)),
    ("20m", _same(14000, 14350)),
    ("17m", _same(18068, 18168)),
    ("15m", _same(21000, 21450)),
    ("12m", _same(24890, 24990)),
    ("10m", _same(28000, 29700)),
    ("6m", {REGION_1: (50_000, 52_000), REGION_2: (50_000, 54_000), REGION_3: (50_000, 54_000)}),
    ("2m", {REGION_1: (144_000, 146_000), REGION_2: (144_000, 148_000), REGION_3: (144_000, 148_000)}),
    ("70cm", {REGION_1: (430_000, 440_000), REGION_2: (420_000, 450_000), REGION_3: (430_000, 440_000)}),
)


def _edges(per_region: dict[str, tuple[float, float]], region: str) -> tuple[float, float] | None:
    if region == EXTENDED:
        return min(lo for lo, _ in per_region.values()), max(hi for _, hi in per_region.values())
    return per_region.get(region)


@cache
def bands_for_region(region: str = DEFAULT_REGION) -> tuple[Band, ...]:
    """Named bands of a region, in lookup order (broadcast first)."""
    if region not in REGIONS:
        raise ValueError(f"unknown ITU region: {region!r}")
    bands = []
    for plan, service, suffix in ((BROADCAST_PLAN, BROADCAST, ""), (AMATEUR_PLAN, AMATEUR, "-ham")):
        for name, per_region in plan:
            edges = _edges(per_region, region)
            if edges:
                lo, hi = edges
                bands.append(Band(name + suffix, name, service, int(round(lo * 1000)), int(round(hi * 1000))))
    return tuple(bands)


def _utility(freq_hz: int) -> Band:
    mhz = freq_hz // 1_000_000
    code = f"{mhz}-{mhz + 1}MHz"
    return Band(code, code, UTILITY, mhz * 1_000_000, (mhz + 1) * 1_000_000 - 1)


def band_for(freq_hz: int, region: str = DEFAULT_REGION) -> Band:
    """The band of a frequency. Outside every plan: a 1 MHz utility slot such as ``4-5MHz``."""
    if freq_hz <= 0:
        raise ValueError("frequency must be positive")
    for band in bands_for_region(region):
        if band.contains(freq_hz):
            return band
    return _utility(freq_hz)


def band_by_code(code: str, region: str = DEFAULT_REGION) -> Band:
    for band in bands_for_region(region):
        if band.code == code:
            return band
    low, sep, rest = code.partition("-")
    if sep and rest.endswith("MHz") and low.isdigit():
        return _utility(int(low) * 1_000_000)
    raise KeyError(code)
