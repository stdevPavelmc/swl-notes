"""The band dial (IDEA.md §4.3): its scale, its stations and where their names go.

Pure logic, no Qt: the widget gives the pixel width and a function that measures text.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from swl_notes.domain.formats import format_khz

MARGIN = 0.15  # the dial shows 15 % of the band's width on each side
NEAR_MINUTES = 60  # "heard at this time": within an hour of the current time of day
DEFAULT_DAYS = 7  # older sessions shown on the dial (⚙ → General → Band dial history)
DAYS_SETTING = "dial_days"
ROWS = 3  # rows of names under the scale
NO_EIBI_BANDS = ("LW", "MW")  # EiBi is shown on shortwave only
STEPS_HZ = (1_000, 5_000, 10_000, 50_000, 100_000, 500_000, 1_000_000, 5_000_000, 10_000_000)
MAX_MINOR_TICKS = 40
MIN_LABEL_PX = 48

ABBREVIATIONS = (
    (r"\bChina National Radio\b", "CNR"),
    (r"\bChina Radio Int(ernational|\.)", "CRI"),
    (r"\bVoice of( the)?\b", "Vo."),
    (r"\b(La )?Voz de\b", "Vz."),
    (r"\bR[aá]dio\b", "R."),
    (r"\bInternationale?\b|\bInternacional\b|\bInt'l\b", "Int."),
    (r"\bNational\b|\bNacional\b", "Nat."),
    (r"\bBroadcasting\b", "Bcg."),
    (r"\bCorporation\b", "Corp."),
    (r"\bService\b", "Svc."),
    (r"\bTelevisi[oó]n\b|\bTelevision\b", "TV"),
    (r"\bWorld\b", "Wld."),
)
SMALL_WORDS = {"of", "the", "de", "del", "la", "el", "y", "and", "do", "da", "für", "vo", "vz"}
CALL_SIGN = re.compile(r"[A-Z0-9]{3,6}")


# -- names ----------------------------------------------------------------------------------
def abbreviate(name: str) -> str:
    """``Radio Rumanía Internacional`` → ``R. Rumanía Int.``; a trailing ``, TN`` goes."""
    text = name
    for pattern, short in ABBREVIATIONS:
        text = re.sub(pattern, short, text)
    text = re.sub(r",.*$", "", text)
    return re.sub(r"\s+", " ", text).strip() or name


def initials(name: str) -> str:
    """The last resort: ``RRI``; a leading call sign or acronym says it all (``WRMI``, ``CNR5``)."""
    words = name.split()
    if words and CALL_SIGN.fullmatch(words[0]):
        return words[0]
    letters = [w[0].upper() for w in re.split(r"[\s.]+", name) if w and w.lower() not in SMALL_WORDS]
    return "".join(letters)[:4] or name[:3]


def fold(text: str) -> list[str]:
    """Two lines, split at the space closest to the middle (one line when there is none)."""
    spaces = [i for i, c in enumerate(text) if c == " "]
    if not spaces:
        return [text]
    cut = min(spaces, key=lambda i: abs(i - len(text) / 2))
    return [text[:cut], text[cut + 1:]]


def name_forms(name: str) -> list[list[str]]:
    """What to try, longest first: full, abbreviated, abbreviated in two lines, initials."""
    short = abbreviate(name)
    forms = [[name]]
    if short != name:
        forms.append([short])
    folded = fold(short)
    if len(folded) == 2:
        forms.append(folded)
    forms.append([initials(name)])
    unique = []
    for f in forms:
        if f not in unique:
            unique.append(f)
    return unique


# -- scale ----------------------------------------------------------------------------------
def dial_range(low_hz: int, high_hz: int) -> tuple[int, int]:
    span = max(high_hz - low_hz, 1_000)
    return max(1, round(low_hz - MARGIN * span)), round(high_hz + MARGIN * span)


@dataclass(frozen=True)
class Tick:
    hz: int
    level: int  # 0 tall (whole MHz), 1 medium (labelled), 2 short
    label: str = ""


def tick_label(hz: int) -> str:
    return f"{hz / 1e6:g}" if hz >= 30_000_000 else format_khz(hz)


def ticks(lo_hz: int, hi_hz: int, width_px: float) -> list[Tick]:
    """MHz tall, labelled steps (100 kHz on most bands) medium, the finest (50 kHz) short.

    The steps follow the width: never more than 40 short ticks, labels at least 48 px apart.
    """
    span = max(hi_hz - lo_hz, 1)
    minor = next((s for s in STEPS_HZ if span / s <= MAX_MINOR_TICKS), STEPS_HZ[-1])
    labelled = next((s for s in STEPS_HZ if s > minor and s / span * width_px >= MIN_LABEL_PX), None)
    out = []
    k = (lo_hz // minor + 1) * minor
    while k < hi_hz:
        is_label = labelled is not None and k % labelled == 0
        whole_mhz = k % 1_000_000 == 0 and (labelled is None or labelled < 1_000_000 or is_label)
        level = 0 if whole_mhz else 1 if is_label else 2
        out.append(Tick(k, level, tick_label(k) if is_label else ""))
        k += minor
    return out


def snap_step(lo_hz: int, hi_hz: int) -> int:
    """Clicking the scale tunes to a round frequency: a tenth of the short-tick step, 1 kHz at least."""
    span = max(hi_hz - lo_hz, 1)
    minor = next((s for s in STEPS_HZ if span / s <= MAX_MINOR_TICKS), STEPS_HZ[-1])
    return max(1_000, minor // 10)


# -- stations -------------------------------------------------------------------------------
@dataclass
class DialStation:
    hz: int
    names: list[str]
    heard: bool  # in the log (else only in EiBi)
    details: list[str] = field(default_factory=list)  # tooltip lines
    in_session: bool = False  # logged in the active session (green); else an older one (cyan)


def near_time_of_day(when: datetime, now: datetime, minutes: int = NEAR_MINUTES) -> bool:
    a = when.hour * 60 + when.minute
    b = now.hour * 60 + now.minute
    d = abs(a - b)
    return min(d, 1440 - d) <= minutes


def dial_stations(heard: Iterable[tuple], eibi: Iterable, now: datetime, days: int = DEFAULT_DAYS,
                  session_id: int | None = None) -> list[DialStation]:
    """Log entries (freq_hz, station, created_utc[, session_id]) and EiBi entries (already filtered),
    merged by frequency (to 0.1 kHz) with each name once.

    The active session's entries all count (green on the dial); older sessions' only when heard in
    the last ``days`` around this time of day (cyan). A frequency in both is the session's.
    """
    by_hz: dict[int, DialStation] = {}
    since = now - timedelta(days=days)
    rows = [(r[0], r[1], r[2], r[3] if len(r) > 3 else None) for r in heard]
    # the session's first, then newest first: the names and details keep that order
    rows.sort(key=lambda r: (session_id is None or r[3] != session_id, -r[2].timestamp()))
    for hz, station, when, sid in rows:
        current = session_id is not None and sid == session_id
        if not current and (when < since or not near_time_of_day(when, now)):
            continue
        key = round(hz / 100) * 100
        s = by_hz.setdefault(key, DialStation(hz, [], True, in_session=current))
        s.heard = True
        s.in_session = s.in_session or current
        if station not in s.names:
            s.names.append(station)
            s.details.append(f"{station} · {when.strftime('%d/%m %H:%M')}z")
    for e in eibi:
        hz = round(e.khz * 1000)
        key = round(hz / 100) * 100
        s = by_hz.setdefault(key, DialStation(hz, [], False))
        if e.station not in s.names:
            s.names.append(e.station)
            s.details.append(f"{e.station} · EiBi {e.hours} {e.language}".rstrip())
    return sorted(by_hz.values(), key=lambda s: s.hz)


# -- label layout ---------------------------------------------------------------------------
@dataclass
class Placement:
    station: DialStation
    lines: list[str]
    row: int  # first row; -1: no room (a dot on the scale)
    x: float = 0.0
    width: float = 0.0


def layout(stations: list[DialStation], x_of: Callable[[int], float], text_width: Callable[[str], float],
           total_width: float, rows: int = ROWS, gap: float = 6.0) -> list[Placement]:
    """Greedy: the session's stations first, then older logged ones, then EiBi, each by frequency;
    each name tries its forms from the longest, on the first row(s) where it fits."""
    used: list[list[tuple[float, float]]] = [[] for _ in range(rows)]

    def free(r: int, x0: float, x1: float) -> bool:
        return all(x1 + gap <= a or x0 >= b + gap for a, b in used[r])

    out = []
    for s in sorted(stations, key=lambda s: (not s.in_session, not s.heard, s.hz)):
        placed = Placement(s, [], -1)
        for lines in name_forms(s.names[0]):
            w = max(text_width(t) for t in lines)
            x0 = min(max(x_of(s.hz) - w / 2, 2.0), max(2.0, total_width - w - 2))
            for r in range(rows - len(lines) + 1):
                if all(free(r + k, x0, x0 + w) for k in range(len(lines))):
                    for k in range(len(lines)):
                        used[r + k].append((x0, x0 + w))
                    placed = Placement(s, lines, r, x0, w)
                    break
            if placed.row >= 0:
                break
        out.append(placed)
    return out
