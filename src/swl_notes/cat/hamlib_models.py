# SPDX-License-Identifier: GPL-3.0-or-later
"""The hamlib model catalogue (from ``rigctl -l``) and the serial ports of this machine."""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from swl_notes import system


@dataclass(frozen=True)
class HamlibModel:
    number: int
    manufacturer: str
    model: str
    status: str

    @property
    def label(self) -> str:
        name = f"{self.manufacturer} {self.model}".strip()
        return f"{name} ({self.number})"


def parse_rigctl_list(text: str) -> list[HamlibModel]:
    """Parse ``rigctl -l``. Columns are fixed width, located from the header line."""
    lines = text.splitlines()
    header = next((ln for ln in lines if "Rig #" in ln and "Mfg" in ln), None)
    if header is None:
        return []
    c_mfg, c_model, c_version, c_status = (header.index(h) for h in ("Mfg", "Model", "Version", "Status"))
    c_macro = header.find("Macro")
    models = []
    for line in lines:
        if line is header or not line[:c_mfg].strip().isdigit():
            continue
        models.append(HamlibModel(
            number=int(line[:c_mfg]),
            manufacturer=line[c_mfg:c_model].strip(),
            model=line[c_model:c_version].strip(),
            status=line[c_status:c_macro if c_macro > 0 else None].strip(),
        ))
    return models


@lru_cache(maxsize=1)
def hamlib_models() -> tuple[HamlibModel, ...]:
    """All models known to the installed hamlib (empty if rigctl is missing)."""
    exe = shutil.which("rigctl")
    if not exe:
        return ()
    try:
        out = system.run([exe, "-l"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    return tuple(parse_rigctl_list(out))


def windows_com_ports(values: Iterable[str] | None = None) -> list[str]:
    """COM ports present now (``HKLM\\HARDWARE\\DEVICEMAP\\SERIALCOMM``), in number order."""
    if values is None:
        values = []
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
                index = 0
                while True:
                    try:
                        _name, value, _kind = winreg.EnumValue(key, index)
                    except OSError:
                        break
                    values.append(str(value))
                    index += 1
        except (ImportError, OSError):  # not Windows, or no serial port at all (no key)
            return []
    ports = {v.strip().upper() for v in values if re.fullmatch(r"\s*COM\d+\s*", v, re.I)}
    return sorted(ports, key=lambda p: int(p[3:]))


def serial_ports(dev: str = "/dev", windows: bool | None = None) -> list[str]:
    """Likely serial ports. Linux: stable names first (udev symlinks such as /dev/ft991a, by-id),
    then ttyUSB/ACM. Windows: COM1, COM3…"""
    if system.IS_WINDOWS if windows is None else windows:
        return windows_com_ports()
    found: list[str] = []
    try:
        for name in sorted(os.listdir(dev)):
            path = os.path.join(dev, name)
            if os.path.islink(path) and os.path.basename(os.path.realpath(path)).startswith(("ttyUSB", "ttyACM")):
                found.append(path)
    except OSError:
        pass
    found += sorted(glob.glob(os.path.join(dev, "serial", "by-id", "*")))
    found += sorted(glob.glob(os.path.join(dev, "ttyUSB*")) + glob.glob(os.path.join(dev, "ttyACM*")))
    return list(dict.fromkeys(found))
