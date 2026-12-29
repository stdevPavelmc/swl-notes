# SPDX-License-Identifier: GPL-3.0-or-later
"""``swl-notes --self-test REPORT.json``: check an installation and write a JSON report.

CI runs it on the installed and portable Windows builds (no window opens). It works from a source
checkout too. Nothing touches the user's data: the database check uses a temporary folder, and
rigctld runs hamlib's dummy radio (model 1) on a free local port; no radio is opened.
"""

from __future__ import annotations

import json
import math
import platform
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from swl_notes import __version__, system

DUMMY_RIG = 1  # hamlib's "Dummy" model: no hardware
TEST_FREQ_HZ = 9_420_000


@dataclass
class Check:
    name: str
    ok: bool
    required: bool
    detail: str
    seconds: float = 0.0


def _database() -> str:
    from swl_notes.db import Store, open_database
    from swl_notes.db.database import SCHEMA_VERSION

    with tempfile.TemporaryDirectory() as tmp:
        conn = open_database(Path(tmp) / "self-test.sqlite")
        try:
            Store(conn).get_operator()
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()
    if version != SCHEMA_VERSION:
        raise RuntimeError(f"schema {version}, expected {SCHEMA_VERSION}")
    return f"schema v{version}"


def _translations() -> str:
    from PySide6.QtWidgets import QApplication

    from swl_notes.app import DEFAULT_LANGUAGE, available_languages, install_translations

    languages = available_languages()
    if "es" not in languages:
        raise RuntimeError(f"no Spanish translation (found {languages})")
    broken = [code for code in languages if not install_translations(QApplication.instance(), code)]
    if broken:
        raise RuntimeError(f"translations that did not load: {broken}")
    install_translations(QApplication.instance(), DEFAULT_LANGUAGE)
    return ", ".join(languages)


def _flac() -> str:
    import numpy
    import soundfile

    rate = 48_000
    tone = (0.2 * numpy.sin(2 * math.pi * 1000 * numpy.arange(rate // 4) / rate)).astype("float32")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "tone.flac"
        soundfile.write(str(path), tone, rate, format="FLAC")
        back, back_rate = soundfile.read(str(path), dtype="float32")
    if back_rate != rate or len(back) != len(tone):
        raise RuntimeError("the FLAC file did not read back")
    return f"libsndfile {soundfile.__libsndfile_version__}"


def _multimedia() -> str:
    from PySide6.QtMultimedia import QMediaDevices

    inputs, outputs = QMediaDevices.audioInputs(), QMediaDevices.audioOutputs()
    return f"{len(inputs)} audio inputs, {len(outputs)} outputs"


def _hamlib_models() -> str:
    from swl_notes.cat.hamlib_models import hamlib_models

    hamlib_models.cache_clear()
    models = hamlib_models()
    if not models:
        raise RuntimeError(f"rigctl not found or lists no models (rigctl: {shutil.which('rigctl')})")
    return f"{len(models)} models from {shutil.which('rigctl')}"


def _rigctld() -> str:
    from swl_notes.cat import RadioCatConfig, RigctldClient, RigctldProcess

    with RigctldProcess(RadioCatConfig(hamlib_model=DUMMY_RIG)) as rig:
        with RigctldClient(port=rig.port, timeout_s=3) as client:
            client.set_freq(TEST_FREQ_HZ)
            freq = client.get_freq()
    if freq != TEST_FREQ_HZ:
        raise RuntimeError(f"set {TEST_FREQ_HZ} Hz, read {freq} Hz")
    return f"dummy rig on {shutil.which('rigctld')}: {freq} Hz"


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found")
    done = system.run([exe, "-hide_banner", "-version"], capture_output=True, text=True, timeout=30)
    if done.returncode != 0:
        raise RuntimeError(f"ffmpeg exit {done.returncode}")
    return f"{done.stdout.splitlines()[0]} ({exe})"


def _spelling() -> str:
    import enchant

    languages = enchant.list_languages()
    missing = [lang for lang in ("es", "en") if not any(tag.startswith(lang) for tag in languages)]
    if missing:
        raise RuntimeError(f"no {' or '.join(missing)} dictionary ({len(languages)} dictionaries)")
    return f"{len(languages)} dictionaries, Spanish and English included"


def _data_folder() -> str:
    from swl_notes.paths import default_data_dir

    portable = " (portable)" if system.portable_data_dir() else ""
    return f"{default_data_dir()}{portable}"


# name, check, required on every platform; hamlib and ffmpeg are required where they are bundled
CHECKS: list[tuple[str, Callable[[], str], bool]] = [
    ("database", _database, True),
    ("translations", _translations, True),
    ("flac", _flac, True),
    ("multimedia", _multimedia, True),
    ("hamlib_models", _hamlib_models, False),
    ("rigctld", _rigctld, False),
    ("ffmpeg", _ffmpeg, False),
    ("spelling", _spelling, False),
    ("data_folder", _data_folder, True),
]
BUNDLED = {"hamlib_models", "rigctld", "ffmpeg", "spelling"}


def run_checks(bundled: bool | None = None, only: set[str] | None = None) -> list[Check]:
    """Run the checks (all, or ``only`` these). ``bundled``: hamlib and ffmpeg must work (default:
    in the frozen build)."""
    bundled = system.app_dir() is not None if bundled is None else bundled
    results = []
    for name, check, required in CHECKS:
        if only is not None and name not in only:
            continue
        required = required or (bundled and name in BUNDLED)
        start = time.monotonic()
        try:
            ok, detail = True, check()
        except Exception as exc:  # noqa: BLE001 - every failure goes into the report
            ok, detail = False, f"{type(exc).__name__}: {exc}"
        results.append(Check(name, ok, required, detail, round(time.monotonic() - start, 3)))
    return results


def report(results: list[Check]) -> dict:
    return {
        "app": "swl-notes",
        "version": __version__,
        "frozen": system.app_dir() is not None,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "ok": all(c.ok for c in results if c.required),
        "checks": [asdict(c) for c in results],
    }


def run_self_test(path: Path, bundled: bool | None = None) -> int:
    """Write the report to ``path``; exit code 0 when every required check passed."""
    data = report(run_checks(bundled))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0 if data["ok"] else 1
