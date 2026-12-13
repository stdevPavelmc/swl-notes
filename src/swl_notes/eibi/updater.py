# SPDX-License-Identifier: GPL-3.0-or-later
"""Keeping the EiBi files of the data folder current (IDEA.md §5.5).

``update()`` is plain Python with the HTTP request injected, so it is tested without a network.
At most one check a day (unless forced), conditional requests (ETag / Last-Modified), and the
previous season's file while the new one is not published yet.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from swl_notes import __version__, system
from swl_notes.eibi.schedule import ENCODING, ScheduleError, parse
from swl_notes.eibi.season import Season, season_for

BASE_URL = "http://www.eibispace.de/dx/"
README = "README.TXT"
FOLDER = "eibi"
STATE_FILE = "state.json"  # ETag / Last-Modified per file and the time of the last check
CHECK_EVERY = timedelta(days=1)
TIMEOUT_S = 30
USER_AGENT = f"SWL-Notes/{__version__} (+EiBi schedule download)"


@dataclass
class Response:
    status: int  # 200, 304, 404… 0 = network error
    body: bytes = b""
    etag: str = ""
    last_modified: str = ""
    error: str = ""


Fetch = Callable[[str, str, str], Response]  # url, etag, last_modified → Response


def http_fetch(url: str, etag: str = "", last_modified: str = "") -> Response:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    if etag:
        request.add_header("If-None-Match", etag)
    if last_modified:
        request.add_header("If-Modified-Since", last_modified)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:
            return Response(reply.status, reply.read(), reply.headers.get("ETag", ""),
                            reply.headers.get("Last-Modified", ""))
    except urllib.error.HTTPError as exc:
        return Response(exc.code, error=str(exc))
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return Response(0, error=str(getattr(exc, "reason", exc)))


@dataclass
class UpdateResult:
    season: Season | None  # the season whose file is in use (None: no file at all)
    changed: bool = False  # a file was downloaded or replaced
    checked: bool = False  # the server was asked (False: checked less than a day ago, or no network)
    error: str = ""
    downloaded: list[str] = field(default_factory=list)


def folder(data_dir: Path) -> Path:
    return Path(data_dir) / FOLDER


def _read_state(data_dir: Path) -> dict:
    try:
        return json.loads((folder(data_dir) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_state(data_dir: Path, state: dict) -> None:
    path = folder(data_dir) / STATE_FILE
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True), encoding="utf-8")
    system.replace(tmp, path)


def local_season(data_dir: Path, when: datetime) -> Season | None:
    """The season to use for ``when``: its own file, else the previous season's, if present."""
    season = season_for(when)
    for candidate in (season, season.previous()):
        if (folder(data_dir) / candidate.file_name).is_file():
            return candidate
    return None


def last_check(data_dir: Path) -> datetime | None:
    value = _read_state(data_dir).get("checked_utc")
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _get(fetch: Fetch, data_dir: Path, state: dict, name: str, validate) -> tuple[str, str]:
    """Download ``name`` if it changed. Returns ("saved" | "same" | "missing" | "error", detail)."""
    target = folder(data_dir) / name
    files = state.setdefault("files", {})
    meta = files.get(name, {}) if target.is_file() else {}
    reply = fetch(BASE_URL + name, meta.get("etag", ""), meta.get("last_modified", ""))
    if reply.status == 304:
        return "same", ""
    if reply.status == 404:
        return "missing", ""
    if reply.status != 200:
        return "error", reply.error or f"HTTP {reply.status}"
    try:
        validate(reply.body)
    except (ScheduleError, UnicodeDecodeError) as exc:
        return "error", f"{name}: {exc}"  # keep the previous good file
    tmp = target.with_name(name + ".part")
    tmp.write_bytes(reply.body)
    system.replace(tmp, target)
    files[name] = {"etag": reply.etag, "last_modified": reply.last_modified}
    return "saved", ""


def _check_schedule(body: bytes) -> None:
    parse(body.decode(ENCODING))


def update(data_dir: Path, now: datetime, fetch: Fetch = http_fetch, force: bool = False) -> UpdateResult:
    folder(data_dir).mkdir(parents=True, exist_ok=True)
    state = _read_state(data_dir)
    checked = last_check(data_dir)
    if not force and checked and now - checked < CHECK_EVERY:
        return UpdateResult(local_season(data_dir, now))
    result = UpdateResult(None, checked=True)
    season = season_for(now)
    outcome, detail = _get(fetch, data_dir, state, season.file_name, _check_schedule)
    if outcome == "missing":  # transition: the new season is not published yet → the previous one
        previous = season.previous()
        prev_outcome, prev_detail = _get(fetch, data_dir, state, previous.file_name, _check_schedule)
        if prev_outcome == "saved":
            result.downloaded.append(previous.file_name)
        elif prev_outcome == "error":
            result.error = prev_detail
    elif outcome == "saved":
        result.downloaded.append(season.file_name)
    elif outcome == "error":
        result.error = detail
    if outcome != "error" or (folder(data_dir) / README).is_file() is False:
        readme_outcome, _ = _get(fetch, data_dir, state, README, lambda body: body.decode(ENCODING))
        if readme_outcome == "saved":
            result.downloaded.append(README)
    result.changed = bool(result.downloaded)
    if not result.error:
        state["checked_utc"] = now.astimezone(UTC).isoformat()
    _write_state(data_dir, state)
    result.season = local_season(data_dir, now)
    return result
