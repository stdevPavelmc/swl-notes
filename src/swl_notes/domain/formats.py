# SPDX-License-Identifier: GPL-3.0-or-later
"""Frequency and time formats (IDEA.md §5.3). Everything is UTC."""

from __future__ import annotations

from datetime import UTC, datetime

DB_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def to_db(dt: datetime) -> str:
    """Store as ``2026-02-01 21:02:00`` (UTC, sortable as text)."""
    if dt.tzinfo is None:
        raise ValueError("naive datetime: use UTC-aware datetimes")
    return dt.astimezone(UTC).strftime(DB_TIME_FORMAT)


def from_db(text: str) -> datetime:
    return datetime.strptime(text, DB_TIME_FORMAT).replace(tzinfo=UTC)


def format_khz(freq_hz: int) -> str:
    """kHz with a decimal point and no trailing zeros: 670000 -> ``670``, 5024800 -> ``5024.8``."""
    whole, rest = divmod(int(freq_hz), 1000)
    if rest == 0:
        return str(whole)
    return f"{whole}.{rest:03d}".rstrip("0")


def parse_khz(text: str) -> int:
    """Inverse of :func:`format_khz`; accepts a comma as decimal separator too. Returns Hz."""
    value = text.strip().replace(",", ".")
    if not value:
        raise ValueError("empty frequency")
    whole, _, frac = value.partition(".")
    if not whole.isdigit() or (frac and not frac.isdigit()) or len(frac) > 3:
        raise ValueError(f"invalid kHz value: {text!r}")
    return int(whole) * 1000 + int((frac + "000")[:3])


def iso_minutes(dt: datetime) -> str:
    """``2026-02-01 21:02``."""
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M")


def hhmm_z(dt: datetime, colon: bool = True) -> str:
    """``21:02z`` (labels) or ``2102z`` (Human Text)."""
    return dt.astimezone(UTC).strftime("%H:%Mz" if colon else "%H%Mz")


def session_label_parts(started: datetime) -> tuple[int, str]:
    """Day of month and ``HH:MMz`` for ``Session d1, 21:02z``; the text itself is translated in the UI."""
    started = started.astimezone(UTC)
    return started.day, hhmm_z(started)


def listened_text(seconds: int | None) -> str:
    """``12 min`` / ``40 s`` / ``1 h 05 min``; empty when unknown."""
    if seconds is None:
        return ""
    if seconds < 60:
        return f"{seconds} s"
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"


def clock_text(seconds: int) -> str:
    """Live counter: ``03:12``, ``1:02:03`` after an hour."""
    h, rest = divmod(max(0, int(seconds)), 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
