# SPDX-License-Identifier: GPL-3.0-or-later
"""Record another program's audio output through PipeWire (IDEA.md §7.3), on Linux.

Qt lists microphones and line inputs, not what a program plays. With PipeWire, ``pw-record
--target <node>`` captures one program's output stream, e.g. GQRX's, without the other
sounds of the desktop (music, notifications) that the speaker monitor would mix in.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass

PREFIX = "pw-stream:"  # how a stream is stored as the "audio input" setting
GQRX_NODE = "GQRX"
OUTPUT_STREAM = "Stream/Output/Audio"


@dataclass(frozen=True)
class PipeWireStream:
    node: str  # PipeWire node.name, e.g. "GQRX"

    @property
    def id(self) -> str:
        return PREFIX + self.node


def stream_from_id(value: str) -> PipeWireStream | None:
    return PipeWireStream(value[len(PREFIX):]) if value.startswith(PREFIX) and len(value) > len(PREFIX) else None


def available() -> bool:
    """pw-record and pw-dump are installed (PipeWire's tools)."""
    return shutil.which("pw-record") is not None and shutil.which("pw-dump") is not None


def playing_streams(run=subprocess.run) -> set[str]:
    """node.name of the programs playing audio right now."""
    try:
        out = run(["pw-dump"], capture_output=True, text=True, timeout=3, check=True).stdout
        objects = json.loads(out or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return set()
    names = set()
    for obj in objects:
        props = (obj.get("info") or {}).get("props") or {}
        if str(props.get("media.class", "")).startswith(OUTPUT_STREAM) and props.get("node.name"):
            names.add(str(props["node.name"]))
    return names


def record_argv(stream: PipeWireStream, rate: int) -> list[str]:
    """Raw signed 16-bit mono at ``rate`` on stdout; never falls back to another source."""
    return ["pw-record", "--target", stream.node, "-P", "{ node.dont-fallback = true }",
            "--rate", str(rate), "--channels", "1", "--format", "s16", "--raw", "-"]
