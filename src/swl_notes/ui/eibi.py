# SPDX-License-Identifier: GPL-3.0-or-later
"""EiBi in the window: background update, the loaded schedule and the Station drop-down lines."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QLocale, QObject, Signal

from swl_notes.eibi import updater
from swl_notes.eibi.codes import APP_LANGUAGES, MODE_HINTS, Codes, load_readme
from swl_notes.eibi.schedule import DAY_NAMES, Match, Schedule, ScheduleError, load
from swl_notes.eibi.season import Season, season_for

AUTO_SETTING = "eibi_auto"


@dataclass(frozen=True)
class EibiItem:
    """One line of the EiBi group in the Station drop-down."""

    text: str
    tooltip: str
    station: str
    language: str  # in the app's language list when known, else EiBi's English name ("" = none)
    mode: str  # "" unless EiBi says (USB, LSB, CW)
    certain: bool


class EibiService(QObject):
    """Owns the EiBi files of the data folder: updates them in a thread, loads them on demand."""

    updated = Signal(object)  # updater.UpdateResult (delivered in the GUI thread)
    busyChanged = Signal(bool)

    def __init__(self, data_dir: Path, fetch: updater.Fetch | None = None, parent=None) -> None:
        super().__init__(parent)
        self.data_dir = Path(data_dir)
        self.fetch = fetch
        self._schedules: dict[str, Schedule] = {}
        self._codes: Codes | None = None
        self._thread: threading.Thread | None = None
        self.last_result: updater.UpdateResult | None = None
        self.updated.connect(self._on_updated)

    # -- update ---------------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start_update(self, now: datetime, force: bool = False, wait: bool = False) -> None:
        """Check the server in a background thread (``wait`` runs it inline, for tests)."""
        if self.busy:
            return

        def work() -> None:
            try:
                result = updater.update(self.data_dir, now, self.fetch or updater.http_fetch, force=force)
            except OSError as exc:  # the data folder itself failed
                result = updater.UpdateResult(updater.local_season(self.data_dir, now), error=str(exc))
            try:
                self.updated.emit(result)  # queued to the GUI thread
            except RuntimeError:  # the window closed meanwhile
                pass

        self.busyChanged.emit(True)
        if wait:
            work()
            return
        self._thread = threading.Thread(target=work, name="swl-notes-eibi", daemon=True)
        self._thread.start()

    def _on_updated(self, result: updater.UpdateResult) -> None:
        self.last_result = result
        self._thread = None
        if result.changed:
            self._schedules.clear()
            self._codes = None
        self.busyChanged.emit(False)

    # -- data -----------------------------------------------------------------------
    def season_for(self, when: datetime) -> Season | None:
        return updater.local_season(self.data_dir, when)

    def schedule(self, when: datetime) -> Schedule | None:
        season = self.season_for(when)
        if season is None:
            return None
        if season.code not in self._schedules:
            try:
                self._schedules[season.code] = load(updater.folder(self.data_dir) / season.file_name, season.code)
            except (OSError, ScheduleError, UnicodeDecodeError):
                return None
        return self._schedules[season.code]

    @property
    def codes(self) -> Codes:
        if self._codes is None:
            self._codes = load_readme(updater.folder(self.data_dir) / updater.README)
        return self._codes

    def matches(self, freq_hz: int, when: datetime) -> tuple[Schedule | None, list[Match]]:
        schedule = self.schedule(when) if freq_hz > 0 else None
        return schedule, (schedule.matches(freq_hz, when) if schedule else [])

    def status(self) -> str:
        """``B26 · downloaded 2026-12-05 · 8 869 entries`` (for ⚙ → General)."""
        now = datetime.now(UTC)
        season = self.season_for(now)
        if season is None:
            return QCoreApplication.translate("Eibi", "No EiBi list yet.")
        path = updater.folder(self.data_dir) / season.file_name
        schedule = self.schedule(now)
        stamp = datetime.fromtimestamp(path.stat().st_mtime, UTC).strftime("%Y-%m-%d")
        text = QCoreApplication.translate("Eibi", "{season} · downloaded {date} · {n} entries").format(
            season=season.code, date=stamp, n=QLocale().toString(len(schedule) if schedule else 0))
        if season != season_for(now):
            text += " · " + QCoreApplication.translate("Eibi", "{season} not published yet").format(
                season=season_for(now).code)
        checked = updater.last_check(self.data_dir)
        if checked:
            text += "\n" + QCoreApplication.translate("Eibi", "Last check: {when}").format(
                when=checked.strftime("%Y-%m-%d %H:%Mz"))
        return text

def _days_text(days: str, locale: QLocale) -> str:
    """``Mo-Fr`` → ``Lun–Vie`` in the interface language; other EiBi day notes stay as they are."""
    def name(code: str) -> str:
        text = locale.dayName(DAY_NAMES.index(code) + 1, QLocale.FormatType.ShortFormat).rstrip(".")
        return text[:1].upper() + text[1:]
    if len(days) == 5 and days[2] == "-" and days[:2] in DAY_NAMES and days[3:] in DAY_NAMES:
        return f"{name(days[:2])}–{name(days[3:])}"
    if days and len(days) % 2 == 0 and all(days[i:i + 2] in DAY_NAMES for i in range(0, len(days), 2)):
        return ", ".join(name(days[i:i + 2]) for i in range(0, len(days), 2))
    return days


def eibi_items(matches: list[Match], codes: Codes, locale: QLocale | None = None,
               translate: Callable[[str, str], str] = QCoreApplication.translate) -> list[EibiItem]:
    locale = locale or QLocale()
    items = []
    for m in matches:
        e = m.entry
        if e.language in APP_LANGUAGES:
            language = translate("Languages", APP_LANGUAGES[e.language])
        elif e.language.startswith("-") or not e.language:
            language = ""
        else:
            language = codes.language_name(e.language)
        mode = MODE_HINTS.get(e.language, e.days if e.days in ("USB", "LSB") else "")
        hours = f"{e.hours[:4]}–{e.hours[5:]}"
        parts = [e.station, language or codes.language_name(e.language), e.target, hours, e.country]
        days = _days_text(e.days, locale)
        if days and e.days not in ("USB", "LSB") and m.certain:
            parts.insert(4, days)
        if not m.certain:
            notes = (("irr", translate("Eibi", "irregular")), ("alt", translate("Eibi", "alternative")),
                     ("test", translate("Eibi", "test")), ("tent", translate("Eibi", "tentative")))
            parts.append(next((label for key, label in notes if e.days.startswith(key)),
                              e.days or translate("Eibi", "possible")))
        text = " · ".join(p for p in parts if p)
        tip = [f"{e.khz:g} kHz · {e.station}",
               translate("Eibi", "Language: {name}").format(name=codes.language_name(e.language) or e.language),
               translate("Eibi", "Target: {name}").format(name=codes.targets.get(e.target, e.target)),
               translate("Eibi", "Country: {name}").format(name=codes.countries.get(e.country, e.country))]
        if e.site:
            tip.append(translate("Eibi", "Transmitter site: {code}").format(code=e.site))
        if e.last_log:
            tip.append(translate("Eibi", "Last reported: {month}/{year}").format(
                month=e.last_log[:2], year=e.last_log[2:]))
        items.append(EibiItem(text, "\n".join(tip), e.station, language, mode, m.certain))
    return items
