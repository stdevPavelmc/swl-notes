# SPDX-License-Identifier: GPL-3.0-or-later
"""Band plan (IDEA.md §5.2): broadcast bands first, then amateur bands, then utility.

Band edges depend on the listener's ITU region (1, 2 or 3). The extra "extended" plan uses,
for every band, the widest edges found in any region, so a band is recognized whatever the
region; it may include frequencies that are not part of that band in a given region.

Broadcast edges follow the ITU Radio Regulations (Article 5); amateur edges follow the IARU
band plans of each region. Where a broadcast and an amateur band overlap, broadcast wins
(e.g. 7250 kHz is 41m in Region 1 and 40m in Region 2).

Broadcasters often sit just outside the shortwave bands (WTWW on 9930 kHz, above 31m). A
frequency that is in no band but within ``OUT_OF_BAND_HZ`` (50 kHz) of a shortwave broadcast band
(120m to 11m) is credited to the nearest such band.

The band is stored as its ``code``; ``label`` is what the tree shows. Amateur codes carry a
``-ham`` suffix because some names exist in both plans (60m, 15m).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

BROADCAST = "broadcast"
AMATEUR = "amateur"
CITIZEN = "citizen"
UTILITY = "utility"

REGION_1 = "1"
REGION_2 = "2"
REGION_3 = "3"
EXTENDED = "extended"
REGIONS = (REGION_1, REGION_2, REGION_3, EXTENDED)
DEFAULT_REGION = EXTENDED

OUT_OF_BAND_HZ = 50_000
SHORTWAVE_BROADCAST = ("120m", "90m", "75m", "60m", "49m", "41m", "31m", "25m", "22m", "19m", "16m",
                       "15m", "13m", "11m")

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

    def distance(self, freq_hz: int) -> int:
        """Hz from the nearest edge; 0 inside the band."""
        return max(self.low_hz - freq_hz, freq_hz - self.high_hz, 0)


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


# Citizens band (CB): 40 channels, 26 965–27 405 kHz, in every region.
CITIZEN_PLAN: tuple[tuple[str, dict[str, tuple[float, float]]], ...] = (
    ("CB", _same(26965, 27405)),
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
    for plan, service, suffix in ((BROADCAST_PLAN, BROADCAST, ""), (AMATEUR_PLAN, AMATEUR, "-ham"),
                                  (CITIZEN_PLAN, CITIZEN, "")):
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
    """The band of a frequency.

    Inside a band: that band. Up to 50 kHz outside a shortwave broadcast band: the nearest one.
    Otherwise: a 1 MHz utility slot such as ``4-5MHz``.
    """
    if freq_hz <= 0:
        raise ValueError("frequency must be positive")
    bands = bands_for_region(region)
    for band in bands:
        if band.contains(freq_hz):
            return band
    near = [(b.distance(freq_hz), b) for b in bands
            if b.service == BROADCAST and b.code in SHORTWAVE_BROADCAST and b.distance(freq_hz) <= OUT_OF_BAND_HZ]
    if near:
        return min(near, key=lambda pair: pair[0])[1]
    return _utility(freq_hz)


def band_by_code(code: str, region: str = DEFAULT_REGION) -> Band:
    for band in bands_for_region(region):
        if band.code == code:
            return band
    low, sep, rest = code.partition("-")
    if sep and rest.endswith("MHz") and low.isdigit():
        return _utility(int(low) * 1_000_000)
    raise KeyError(code)


# -- band list of the band box (IDEA.md §4.4) ---------------------------------------------------
HF_AMATEUR = ("160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m")


@dataclass(frozen=True)
class BandChoice:
    """A row of the band list: where clicking it tunes, and with which mode."""

    code: str
    label: str
    service: str
    low_hz: int  # edges in the listener's region (in any region when not available)
    high_hz: int
    start_hz: int
    mode: str
    available: bool  # the band exists in the listener's region


def _start_hz(name: str, low_hz: int, region: str) -> int:
    """The bottom of the band; LW and MW start on their first channel (9 kHz, 10 kHz in Region 2)."""
    if name not in ("LW", "MW"):
        return low_hz
    step = 10_000 if region == REGION_2 and name == "MW" else 9_000
    return -(-low_hz // step) * step


def _default_mode(name: str, service: str, low_hz: int) -> str:
    if service == AMATEUR:
        return "USB" if low_hz >= 10_000_000 or name == "60m" else "LSB"  # 60m is USB by convention
    return "FM" if name == "FM" else "AM"


def band_columns(region: str = DEFAULT_REGION) -> tuple[tuple[BandChoice, ...], tuple[BandChoice, ...]]:
    """(broadcast + CB + FM, HF amateur) for the band list, in frequency order."""
    if region not in REGIONS:
        raise ValueError(f"unknown ITU region: {region!r}")

    def choice(name: str, per_region: dict, service: str, code: str) -> BandChoice:
        edges = _edges(per_region, region)
        lo, hi = edges or _edges(per_region, EXTENDED)
        low_hz, high_hz = int(round(lo * 1000)), int(round(hi * 1000))
        return BandChoice(code, name, service, low_hz, high_hz, _start_hz(name, low_hz, region),
                          _default_mode(name, service, low_hz), edges is not None)

    broadcast = [choice(n, e, BROADCAST, n) for n, e in BROADCAST_PLAN if n != "FM"]
    broadcast += [choice(n, e, CITIZEN, n) for n, e in CITIZEN_PLAN]
    broadcast += [choice(n, e, BROADCAST, n) for n, e in BROADCAST_PLAN if n == "FM"]
    amateur = [choice(n, e, AMATEUR, n + "-ham") for n, e in AMATEUR_PLAN if n in HF_AMATEUR]
    return tuple(broadcast), tuple(amateur)
