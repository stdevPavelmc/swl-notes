# SPDX-License-Identifier: GPL-3.0-or-later
"""Record a test FLAC (24 kHz mono) from an audio input and report levels.

Examples:
  python3 -m swl_notes.tools.audio_probe --list
  python3 -m swl_notes.tools.audio_probe --device "USB Audio" --seconds 15 --out prueba.flac
  python3 -m swl_notes.tools.audio_probe --force-48k     # test the 48 kHz -> 24 kHz path
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QTimer

from swl_notes.audio.recorder import AudioRecorder, default_input, input_devices


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="audio_probe", description=__doc__.split("\n\n")[0])
    parser.add_argument("--list", action="store_true", help="list audio inputs and exit")
    parser.add_argument("--device", help="part of the input device name (default: system default)")
    parser.add_argument("--seconds", type=float, default=10.0)
    parser.add_argument("--out", default="swl-notes-test.flac")
    parser.add_argument("--force-48k", action="store_true", help="capture at 48 kHz and decimate")
    args = parser.parse_args(argv)

    app = QCoreApplication(sys.argv[:1])
    devices = input_devices()
    default = default_input()
    if args.list:
        for dev in devices:
            mark = "*" if dev.id() == default.id() else " "
            print(f"{mark} {dev.description()}  [{dev.minimumSampleRate()}-{dev.maximumSampleRate()} Hz]")
        return 0

    device = default
    if args.device:
        matches = [d for d in devices if args.device.lower() in d.description().lower()]
        if not matches:
            print(f"No input matches '{args.device}'. Use --list.", file=sys.stderr)
            return 1
        device = matches[0]

    recorder = AudioRecorder()
    out = Path(args.out).resolve()
    try:
        plan = recorder.start(out, device, max_seconds=args.seconds, force_48k=args.force_48k)
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    path_desc = "48 kHz -> 24 kHz (decimated)" if plan.decimated else "24 kHz native"
    print(f"Device  : {device.description()}")
    print(f"Capture : {path_desc}, {'mono' if plan.channels == 1 else 'stereo -> mono'}")
    print(f"Recording {args.seconds:.0f} s to {out} …")

    def on_progress(sec: float) -> None:
        print(f"\r  {int(sec) // 60}:{int(sec) % 60:02d} / {int(args.seconds) // 60}:{int(args.seconds) % 60:02d}",
              end="", flush=True)

    recorder.progress.connect(on_progress)
    recorder.finished.connect(lambda *_: app.quit())
    QTimer.singleShot(int((args.seconds + 5) * 1000), recorder.stop)  # safety net
    app.exec()

    writer = recorder.writer
    assert writer is not None
    size_kb = out.stat().st_size / 1024
    print(f"\nDone    : {writer.seconds:.1f} s · {size_kb:.0f} KiB ({size_kb / max(writer.seconds, 1e-9) * 60 / 1024:.2f} MiB/min)")
    print(f"Levels  : peak {writer.peak_dbfs:.1f} dBFS · RMS {writer.rms_dbfs:.1f} dBFS")
    if writer.peak >= 32767:
        print("WARNING : the input clipped; lower the recording level.")
    elif writer.peak_dbfs < -40:
        print("WARNING : very low level; check the input device and its gain.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
