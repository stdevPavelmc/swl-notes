# SPDX-License-Identifier: GPL-3.0-or-later
"""EiBi seasons: A = summer (last Sunday of March → last Sunday of October), B = winter.

The two digits are the year the season starts: B26 runs from October 2026 to March 2027.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta


def last_sunday(year: int, month: int) -> date:
    first_next = date(year + (month == 12), month % 12 + 1, 1)
    last = first_next - timedelta(days=1)
    return last - timedelta(days=(last.weekday() + 1) % 7)


@dataclass(frozen=True, order=True)
class Season:
    year: int  # full year the season starts in
    letter: str  # "A" (summer) or "B" (winter)

    @property
    def code(self) -> str:
        return f"{self.letter}{self.year % 100:02d}"

    @property
    def file_name(self) -> str:
        return f"sked-{self.code.lower()}.csv"  # names on the server are lower case

    @property
    def start(self) -> datetime:
        month = 3 if self.letter == "A" else 10
        return datetime.combine(last_sunday(self.year, month), datetime.min.time(), UTC)

    @property
    def end(self) -> datetime:
        return self.next().start

    def next(self) -> Season:
        return Season(self.year, "B") if self.letter == "A" else Season(self.year + 1, "A")

    def previous(self) -> Season:
        return Season(self.year - 1, "B") if self.letter == "A" else Season(self.year, "A")


def season_for(when: datetime) -> Season:
    when = when.astimezone(UTC)
    year = when.year
    a_start = Season(year, "A").start
    b_start = Season(year, "B").start
    if when < a_start:
        return Season(year - 1, "B")
    if when < b_start:
        return Season(year, "A")
    return Season(year, "B")
