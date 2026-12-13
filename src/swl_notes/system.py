# SPDX-License-Identifier: GPL-3.0-or-later
"""Operating-system details: the Windows build's bundled tools, portable mode and console windows.

The Windows build (PyInstaller, see ``windows/``) is one folder::

    SWL Notes\\swl-notes.exe
    SWL Notes\\hamlib\\bin\\rigctld.exe, rigctl.exe, *.dll
    SWL Notes\\ffmpeg\\bin\\ffmpeg.exe, ffprobe.exe
    SWL Notes\\portable.txt          (only in the portable .zip: the data folder is SWL Notes\\data)

On Linux none of this exists and nothing changes: the tools come from the distribution.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, MutableMapping
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
PORTABLE_MARKER = "portable.txt"
PORTABLE_DATA_DIR = "data"
BUNDLED_TOOL_DIRS = (("hamlib", "bin"), ("ffmpeg", "bin"))
# A console program started from a windowed app opens a console window on Windows; this hides it.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def app_dir() -> Path | None:
    """Folder of the frozen executable (the Windows build); None when running from Python."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return None


def bundled_tool_dirs(base: Path) -> list[Path]:
    return [d for d in (base.joinpath(*parts) for parts in BUNDLED_TOOL_DIRS) if d.is_dir()]


def add_bundled_tools_to_path(base: Path | None = None,
                              environ: MutableMapping[str, str] = os.environ) -> list[Path]:
    """Put the bundled hamlib and ffmpeg first on PATH, so ``shutil.which`` finds them."""
    base = app_dir() if base is None else base
    if base is None:
        return []
    dirs = bundled_tool_dirs(Path(base))
    if dirs:
        environ["PATH"] = os.pathsep.join([*(str(d) for d in dirs), environ.get("PATH", "")])
    return dirs


def portable_data_dir(base: Path | None = None) -> Path | None:
    """``<app>\\data`` when the app runs from the portable .zip (``portable.txt`` next to the exe)."""
    base = app_dir() if base is None else base
    if base is not None and (Path(base) / PORTABLE_MARKER).is_file():
        return Path(base) / PORTABLE_DATA_DIR
    return None


def _quiet(kwargs: dict) -> dict:
    # No stdin: a windowed Windows program has no console handle to pass on (WinError 6), and
    # tools such as ffmpeg must not wait for keys.
    kwargs.setdefault("stdin", subprocess.DEVNULL)
    if kwargs.pop("text", False):  # tool output in UTF-8 whatever the Windows code page is
        kwargs.setdefault("encoding", "utf-8")
        kwargs.setdefault("errors", "replace")
    if NO_WINDOW:
        kwargs.setdefault("creationflags", NO_WINDOW)
    return kwargs


def run(argv: list[str], **kwargs) -> subprocess.CompletedProcess:
    """``subprocess.run`` without a console window on Windows."""
    return subprocess.run(argv, **_quiet(kwargs))  # noqa: PLW1510 - callers decide on check


def popen(argv: list[str], **kwargs) -> subprocess.Popen:
    """``subprocess.Popen`` without a console window on Windows."""
    return subprocess.Popen(argv, **_quiet(kwargs))


def restart_argv() -> tuple[str, list[str]]:
    """Program and arguments to start this app again (``python -m swl_notes …`` or the frozen exe)."""
    if getattr(sys, "frozen", False):
        return sys.executable, sys.argv[1:]
    return sys.executable, sys.orig_argv[1:]


# Windows refuses to replace or delete a file that another program has open (the audio player,
# Explorer's preview, an antivirus scan). Those locks last moments: retry for about 1.5 s.
LOCK_RETRY_DELAYS = (0.05, 0.1, 0.2, 0.4, 0.8)


def _retry_locked(action: Callable, *args, windows: bool | None = None, sleep: Callable = time.sleep):
    retry = IS_WINDOWS if windows is None else windows
    for delay in (*(LOCK_RETRY_DELAYS if retry else ()), None):
        try:
            return action(*args)
        except PermissionError:
            if delay is None:
                raise
            sleep(delay)
    return None


def replace(src: str | os.PathLike, dst: str | os.PathLike, **kw) -> None:
    """``os.replace``, retried while Windows reports the file in use."""
    _retry_locked(os.replace, src, dst, **kw)


def rmtree(path: str | os.PathLike, **kw) -> None:
    """``shutil.rmtree``, retried while Windows reports a file in use."""
    _retry_locked(shutil.rmtree, path, **kw)


def unlink(path: str | os.PathLike, **kw) -> None:
    """Delete a file if it exists, retried while Windows reports it in use."""
    _retry_locked(Path(path).unlink, True, **kw)
