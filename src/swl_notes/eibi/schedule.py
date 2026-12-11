# SPDX-License-Identifier: GPL-3.0-or-later
"""Reading an EiBi ``sked-*.csv`` and finding what is on the air at a frequency and UTC time.

Format (EiBi README, section C): ``kHz;Time(UTC);Days;ITU;Station;Lng;Target;Remarks;P;Start;Stop``.
The file is Latin-1 with CRLF line ends; the first line is a header starting ``kHz:75;Time(UTC):93;``.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

HEADER_PREFIX = "kHz:75;Time(UTC):93;"
ENCODING = "latin-1"
DAY_NAMES = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
DEFAULT_TOLERANCE_HZ = 1000  # EiBi lists the nominal frequency
UNCERTAIN = ("irr", "alt", "tent", "test", "Haj", "Ram", "harm", "imod")


class ScheduleError(ValueError):
    """Not an EiBi CSV (wrong header or too many malformed lines)."""


@dataclass(frozen=True)
class EibiEntry:
    khz: float
    start: int  # minutes after 00:00 UTC
    end: int  # minutes; 1440 = 24:00
    days: str
    country: str  # ITU code of the station's home country
    station: str
    language: str  # EiBi language code ("S", "E", "-CW"…)
    target: str
    site: str  # transmitter-site code (EiBi "Remarks")
    persistence: int
    start_date: str  # ddmm, for persistence 6
    stop_date: str
    last_log: str  # "1026" from "[1026]": last heard in October 2026

    @property
    def hours(self) -> str:
        return f"{self.start // 60:02d}{self.start % 60:02d}-{self.end // 60:02d}{self.end % 60:02d}"


@dataclass(frozen=True)
class Match:
    entry: EibiEntry
    certain: bool  # False: irregular / alternative / test / unknown days
    distance_hz: int


def _minutes(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[2:4])


def parse_line(line: str) -> EibiEntry | None:
    fields = line.rstrip("\r\n").split(";")
    if len(fields) < 11:
        return None
    try:
        khz = float(fields[0])
        start_s, _, end_s = fields[1].partition("-")
        start, end = _minutes(start_s), _minutes(end_s)
        persistence = int(fields[8] or 1)
    except (ValueError, IndexError):
        return None
    stop = fields[10].strip()
    last = ""
    bracket = re.search(r"\[(\d{4})\]", stop)
    if bracket:
        last = bracket.group(1)
        stop = stop[: bracket.start()].strip()
    return EibiEntry(khz, start, end, fields[2].strip(), fields[3].strip(), fields[4].strip(), fields[5].strip(),
                     fields[6].strip(), fields[7].strip(), persistence, fields[9].strip(), stop, last)


def _day_set(spec: str) -> set[int] | None:
    """Weekdays (0 = Monday) of a Days field, or None if it is not a weekday pattern."""
    if spec.isdigit():
        return {int(c) - 1 for c in spec if "1" <= c <= "7"}
    days: set[int] = set()
    for part in spec.split(","):
        if re.fullmatch(r"(Mo|Tu|We|Th|Fr|Sa|Su)-(Mo|Tu|We|Th|Fr|Sa|Su)", part):
            a, b = DAY_NAMES.index(part[:2]), DAY_NAMES.index(part[3:])
            i = a
            while True:
                days.add(i)
                if i == b:
                    break
                i = (i + 1) % 7
        elif part and len(part) % 2 == 0 and all(part[i:i + 2] in DAY_NAMES for i in range(0, len(part), 2)):
            days.update(DAY_NAMES.index(part[i:i + 2]) for i in range(0, len(part), 2))
        else:
            return None
    return days


def day_matches(spec: str, day: datetime) -> bool | None:
    """True / False, or None when EiBi only says it is possible (irregular, alternative, test…)."""
    spec = spec.strip()
    if not spec or spec in ("USB", "LSB"):
        return True
    if any(spec.startswith(u) for u in UNCERTAIN):
        return None
    days = _day_set(spec)
    if days is not None:
        return day.weekday() in days
    date_match = re.fullmatch(r"(\d{1,2})(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)", spec)
    if date_match:
        return (day.day, day.month) == (int(date_match.group(1)), MONTHS.index(date_match.group(2)) + 1)
    nth = re.fullmatch(r"([1-4])\.(Mo|Tu|We|Th|Fr|Sa|Su)", spec)
    if nth:
        return day.weekday() == DAY_NAMES.index(nth.group(2)) and (day.day - 1) // 7 + 1 == int(nth.group(1))
    return None


def _ddmm_ok(entry: EibiEntry, when: datetime) -> bool:
    """Persistence 6: only between the start and stop dates (ddmm, the season may cross New Year)."""
    def as_date(ddmm: str, year: int):
        try:
            return datetime(year, int(ddmm[2:4]), int(ddmm[:2]), tzinfo=UTC).date()
        except ValueError:
            return None
    day = when.date()
    start = as_date(entry.start_date, day.year) if len(entry.start_date) == 4 else None
    stop = as_date(entry.stop_date, day.year) if len(entry.stop_date) == 4 else None
    if start and stop and stop < start:  # e.g. 0112 → 3101
        return day >= start or day <= stop
    return (start is None or day >= start) and (stop is None or day <= stop)


def on_air(entry: EibiEntry, when: datetime) -> bool | None:
    """Is the broadcast on at ``when`` (UTC)? None = possibly (uncertain days)."""
    if entry.persistence == 8:
        return False
    when = when.astimezone(UTC)
    minute = when.hour * 60 + when.minute
    if entry.end > entry.start or (entry.start == 0 and entry.end in (0, 1440)):
        if not entry.start <= minute < (entry.end or 1440):
            return False
        day = when
    else:  # crosses midnight: after 00:00 it is the previous day's broadcast
        if minute >= entry.start:
            day = when
        elif minute < entry.end:
            day = when - timedelta(days=1)
        else:
            return False
    if entry.persistence == 6 and not _ddmm_ok(entry, day):
        return False
    return day_matches(entry.days, day)


class Schedule:
    """One season's entries, indexed by whole kHz."""

    def __init__(self, entries: list[EibiEntry], season_code: str = "") -> None:
        self.entries = entries
        self.season_code = season_code
        self._by_khz: dict[int, list[EibiEntry]] = defaultdict(list)
        for e in entries:
            self._by_khz[int(e.khz)].append(e)

    def __len__(self) -> int:
        return len(self.entries)

    def matches(self, freq_hz: int, when: datetime, tolerance_hz: int = DEFAULT_TOLERANCE_HZ) -> list[Match]:
        """Entries on the air within the tolerance, closest first; uncertain ones last."""
        found = []
        low, high = (freq_hz - tolerance_hz) // 1000, (freq_hz + tolerance_hz) // 1000
        for khz in range(low - 1, high + 2):
            for e in self._by_khz.get(khz, ()):
                distance = abs(round(e.khz * 1000) - freq_hz)
                if distance > tolerance_hz:
                    continue
                state = on_air(e, when)
                if state is False:
                    continue
                found.append(Match(e, state is True, distance))
        found.sort(key=lambda m: (not m.certain, m.distance_hz, m.entry.start, m.entry.station))
        return found


def parse(text: str, season_code: str = "") -> Schedule:
    lines = text.splitlines()
    if not lines or not lines[0].startswith(HEADER_PREFIX):
        raise ScheduleError("not an EiBi CSV file (unexpected header)")
    entries, bad = [], 0
    for line in lines[1:]:
        if not line.strip():
            continue
        entry = parse_line(line)
        if entry is None:
            bad += 1
        else:
            entries.append(entry)
    if bad > max(10, len(entries) // 20):  # more than 5 % broken: refuse it
        raise ScheduleError(f"{bad} malformed lines")
    return Schedule(entries, season_code)


def load(path: Path, season_code: str = "") -> Schedule:
    return parse(Path(path).read_bytes().decode(ENCODING), season_code)


# -- broadcast only (the band dial, IDEA.md §4.3) ---------------------------------------------
SHORTWAVE_KHZ = (1700.0, 30000.0)  # EiBi is shown on shortwave only, never on LW or MW
UTILITY_LANGUAGES = {"-CW", "-EC", "-HF", "-TS", "-TY"}  # Morse, empty carrier, HFDL, time signal, RTTY…
# EiBi has no "utility" flag (its persistence 90+ is unused), so the name tells: these hide
# jammers, Volmet, weather fax, navies, coast guards, spy numbers, DRM ("DIGITAL") and the like.
UTILITY_NAMES = re.compile(
    r"jammer|firedrake|volmet|hfdl|ldoc|meteo|met\.? ?fax|\bfax\b|\bwx\b|weather|navy|naval|military|"
    r"air ?force|\braf\b|coast ?guard|coastgd|marine|maritime|fish\.|spy|numbers|time signal|rtty|sitor|"
    r"\bdrm\b|digital|teleswitch|rfid|buzzer|squeaky wheel|sub comms|trading|beacon|\busb\b|\bfsk\b",
    re.IGNORECASE)


def is_broadcast(entry: EibiEntry) -> bool:
    """A plain shortwave broadcast (no utility, digital, military… transmissions)."""
    return (SHORTWAVE_KHZ[0] <= entry.khz <= SHORTWAVE_KHZ[1] and entry.language not in UTILITY_LANGUAGES
            and not UTILITY_NAMES.search(entry.station))
