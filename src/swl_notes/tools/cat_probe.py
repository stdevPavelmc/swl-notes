# SPDX-License-Identifier: GPL-3.0-or-later
"""Probe a radio through rigctld: identity, frequency, mode, S-meter and response times.

Examples:
  # Connect to an already running rigctld (external backend)
  python3 -m swl_notes.tools.cat_probe --host 127.0.0.1 --port 4532

  # Let SWL Notes launch its own rigctld (managed backend), e.g. a Yaesu FT-991A at 38400 bps
  python3 -m swl_notes.tools.cat_probe --model 1035 --serial /dev/ttyUSB0 --baud 38400   (Windows: --serial COM3)

  # Find the hamlib model number
  python3 -m swl_notes.tools.cat_probe --list-models ft-991

The probe never transmits. ``--test-write`` changes the frequency by +1 kHz and then restores it.
"""

from __future__ import annotations

import argparse
import math
import shutil
import statistics
import sys
import time

from swl_notes import system
from swl_notes.cat import CatBackend, RadioCatConfig, RigctldClient, RigctldProcess, RigError, format_s_meter


def list_models(pattern: str) -> int:
    exe = shutil.which("rigctl")
    if not exe:
        print("rigctl not found: install hamlib (Debian/Ubuntu: libhamlib-utils; the Windows build includes it)",
              file=sys.stderr)
        return 1
    out = system.run([exe, "-l"], capture_output=True, text=True, check=False).stdout
    lines = out.splitlines()
    header, rows = lines[:1], [ln for ln in lines[1:] if pattern.lower() in ln.lower()]
    print("\n".join(header + rows) if rows else f"No hamlib model matches '{pattern}'.")
    return 0


def timed(fn, samples: int) -> list[float]:
    times = []
    for _ in range(samples):
        start = time.perf_counter()
        fn()
        times.append((time.perf_counter() - start) * 1000)
    return times


def ceil_to(value: float, step: int) -> int:
    return int(math.ceil(value / step) * step)


def suggest_interval(times_ms: list[float]) -> int:
    """Poll interval that keeps the radio busy at most ~25 % of the time, never below 250 ms."""
    p95 = sorted(times_ms)[max(0, math.ceil(0.95 * len(times_ms)) - 1)]
    return max(250, ceil_to(4 * p95, 50))


def describe(times_ms: list[float]) -> str:
    return f"avg {statistics.mean(times_ms):6.1f} ms · max {max(times_ms):6.1f} ms"


def probe(client: RigctldClient, samples: int, test_write: bool) -> None:
    info = client.get_info()
    print(f"Radio info      : {info or '(not reported)'}")
    freq = client.get_freq()
    mode = client.get_mode()
    print(f"Frequency       : {freq / 1000:.3f} kHz")
    print(f"Mode            : {mode.mode} (hamlib {mode.raw}, passband {mode.passband_hz} Hz)")

    strength = client.supports_strength()
    if strength:
        db = client.get_strength_db()
        print(f"S-meter         : {format_s_meter(db)} ({db:+d} dB rel. S9)")
    else:
        print("S-meter         : not reported by this radio (SWL Notes will use SINPO only)")

    print(f"\nTiming over {samples} reads:")
    t_freq = timed(client.get_freq, samples)
    t_mode = timed(client.get_mode, samples)
    print(f"  get_freq      : {describe(t_freq)}")
    print(f"  get_mode      : {describe(t_mode)}")
    poll_freq = suggest_interval([f + m for f, m in zip(t_freq, t_mode)])
    poll_level = None
    if strength:
        t_level = timed(client.get_strength_db, samples)
        print(f"  get STRENGTH  : {describe(t_level)}")
        poll_level = suggest_interval(t_level)

    if test_write:
        print("\nWrite test (frequency +1 kHz, then restore):")
        target = freq + 1000
        client.set_freq(target)
        time.sleep(0.3)
        read_back = client.get_freq()
        client.set_freq(freq)
        time.sleep(0.3)
        restored = client.get_freq()
        ok = read_back == target and restored == freq
        print(f"  set {target} Hz -> read {read_back} Hz · restored {restored} Hz · {'OK' if ok else 'MISMATCH'}")

    print("\nSuggested settings for this radio:")
    print(f"  Frequency/mode poll interval : {poll_freq} ms")
    print(f"  S-meter poll interval        : {f'{poll_level} ms' if poll_level else '0 (disabled)'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cat_probe", description=__doc__.split("\n\n")[0])
    parser.add_argument("--list-models", metavar="PATTERN", help="search hamlib models and exit")
    ext = parser.add_argument_group("external rigctld")
    ext.add_argument("--host", default="127.0.0.1")
    ext.add_argument("--port", type=int, default=4532)
    man = parser.add_argument_group("managed rigctld (launched by this tool)")
    man.add_argument("--model", type=int, help="hamlib model number (see --list-models)")
    man.add_argument("--serial", help="serial device, e.g. /dev/ttyUSB0 or COM3")
    man.add_argument("--baud", type=int)
    man.add_argument("--data-bits", type=int)
    man.add_argument("--stop-bits", type=int)
    man.add_argument("--parity", choices=["None", "Odd", "Even", "Mark", "Space"])
    man.add_argument("--handshake", choices=["None", "XONXOFF", "Hardware"])
    man.add_argument("--civ", help="CI-V address (Icom)")
    man.add_argument("--timeout", type=int, default=1000, help="hamlib timeout in ms")
    parser.add_argument("--samples", type=int, default=20, help="reads per timing test")
    parser.add_argument("--test-write", action="store_true", help="also test setting the frequency")
    args = parser.parse_args(argv)

    if args.list_models:
        return list_models(args.list_models)

    process = None
    try:
        if args.model is not None:
            cfg = RadioCatConfig(
                backend=CatBackend.MANAGED,
                hamlib_model=args.model,
                serial_port=args.serial,
                baud=args.baud,
                data_bits=args.data_bits,
                stop_bits=args.stop_bits,
                parity=args.parity,
                handshake=args.handshake,
                civ_address=args.civ,
                timeout_ms=args.timeout,
            )
            process = RigctldProcess(cfg)
            port = process.start()
            print(f"Managed rigctld started on 127.0.0.1:{port}")
            client = RigctldClient("127.0.0.1", port, timeout_s=max(2.0, args.timeout / 500))
        else:
            print(f"Connecting to rigctld at {args.host}:{args.port}")
            client = RigctldClient(args.host, args.port)
        with client:
            probe(client, args.samples, args.test_write)
        return 0
    except (RigError, RuntimeError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        if process is not None:
            process.stop()


if __name__ == "__main__":
    raise SystemExit(main())
