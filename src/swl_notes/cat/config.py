# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-radio CAT configuration (IDEA.md §7.2)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class CatBackend(str, Enum):
    MANAGED = "managed"  # SWL Notes launches and stops its own rigctld
    EXTERNAL = "external"  # connect as a client to an already running rigctld


PARITIES = ("None", "Odd", "Even", "Mark", "Space")
HANDSHAKES = ("None", "XONXOFF", "Hardware")


@dataclass
class RadioCatConfig:
    backend: CatBackend = CatBackend.MANAGED

    # Managed backend: how rigctld talks to the radio.
    hamlib_model: int | None = None
    serial_port: str | None = None
    baud: int | None = None
    data_bits: int | None = None
    stop_bits: int | None = None
    parity: str | None = None
    handshake: str | None = None
    civ_address: str | None = None

    # External backend: where rigctld listens. Managed: filled in with the local port in use.
    host: str = "127.0.0.1"
    port: int = 4532

    # Timing (milliseconds).
    poll_freq_ms: int = 250
    poll_level_ms: int = 250
    debounce_ms: int = 150
    timeout_ms: int = 1000
    retry: int = 2
    write_delay_ms: int = 0
    post_write_delay_ms: int = 0


def cat_config_from_row(row) -> RadioCatConfig:
    """Build the CAT configuration from a ``radio`` table row (sqlite3.Row or dict)."""
    def get(key, default=None):
        value = row[key]
        return default if value is None else value

    return RadioCatConfig(
        backend=CatBackend(get("cat_backend", "managed")),
        hamlib_model=row["hamlib_model"],
        serial_port=row["serial_port"],
        baud=row["baud"],
        data_bits=row["data_bits"],
        stop_bits=row["stop_bits"],
        parity=row["parity"],
        handshake=row["handshake"],
        civ_address=row["civ_address"],
        host=get("rigctld_host", "127.0.0.1"),
        port=get("rigctld_port", 4532),
        poll_freq_ms=get("poll_freq_ms", 250),
        poll_level_ms=get("poll_level_ms", 250),
        debounce_ms=get("debounce_ms", 150),
        timeout_ms=get("timeout_ms", 1000),
        retry=get("retry", 2),
        write_delay_ms=get("write_delay_ms", 0),
        post_write_delay_ms=get("post_write_delay_ms", 0),
    )
