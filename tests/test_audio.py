# SPDX-License-Identifier: GPL-3.0-or-later
"""Decimation, FLAC writing and capture-format selection."""

import numpy as np
import pytest
import soundfile

from swl_notes.audio.decimate import Decimator2
from swl_notes.audio.flac import FlacWriter

RATE_IN = 48_000


def tone(freq_hz: float, seconds: float = 0.5, amplitude: float = 10_000) -> np.ndarray:
    t = np.arange(int(RATE_IN * seconds)) / RATE_IN
    return (amplitude * np.sin(2 * np.pi * freq_hz * t)).astype(np.int16)


def rms(x: np.ndarray) -> float:
    x = x.astype(np.float64)[200:]  # skip the filter start-up
    return float(np.sqrt(np.mean(x * x)))


def test_decimator_halves_length_and_keeps_passband():
    x = tone(1_000)
    y = Decimator2().process(x)
    assert y.dtype == np.int16
    assert y.size == x.size // 2
    assert rms(y) == pytest.approx(rms(x), rel=0.02)  # 1 kHz passes unchanged


@pytest.mark.parametrize("freq", [8_000, 10_000])
def test_decimator_passband_flat_to_10k(freq):
    x = tone(freq)
    assert rms(Decimator2().process(x)) == pytest.approx(rms(x), rel=0.05)


@pytest.mark.parametrize("freq", [14_000, 15_000, 20_000])
def test_decimator_rejects_aliasing(freq):
    # Above the new Nyquist (12 kHz) these would fold back into the audio band.
    x = tone(freq)
    attenuation_db = 20 * np.log10(rms(Decimator2().process(x)) / rms(x) + 1e-12)
    assert attenuation_db < -60


def test_decimator_streaming_matches_one_shot():
    rng = np.random.default_rng(1)
    x = rng.integers(-20_000, 20_000, size=9_601).astype(np.int16)
    whole = Decimator2().process(x)
    dec = Decimator2()
    parts, pos = [], 0
    for size in (1, 7, 480, 333, 1024, 2, 9_601):
        parts.append(dec.process(x[pos : pos + size]))
        pos += size
    assert np.array_equal(np.concatenate(parts), whole)


def test_flac_writer_roundtrip(tmp_path):
    path = tmp_path / "rec.flac"
    writer = FlacWriter(path)
    data = (np.sin(np.linspace(0, 200 * np.pi, 24_000)) * 8_000).astype(np.int16)
    writer.write(data[:10_000])
    writer.write(data[10_000:])
    writer.close()
    info = soundfile.info(str(path))
    assert (info.samplerate, info.channels, info.format, info.subtype) == (24_000, 1, "FLAC", "PCM_16")
    assert info.frames == 24_000 and writer.seconds == pytest.approx(1.0)
    back, _ = soundfile.read(str(path), dtype="int16")
    assert np.array_equal(back, data)  # lossless
    assert -12.5 < writer.peak_dbfs < -12  # 8000/32768 = -12.2 dBFS


class FakeDevice:
    def __init__(self, supported):
        self.supported = supported  # set of (rate, channels)

    def isFormatSupported(self, fmt):
        return (fmt.sampleRate(), fmt.channelCount()) in self.supported

    def description(self):
        return "fake"


@pytest.mark.parametrize(
    "supported, force, expected",
    [
        ({(24_000, 1), (48_000, 1)}, False, (24_000, 1, False)),
        ({(48_000, 1)}, False, (48_000, 1, True)),
        ({(48_000, 2)}, False, (48_000, 2, True)),
        ({(24_000, 1), (48_000, 1)}, True, (48_000, 1, True)),
    ],
)
def test_plan_capture(supported, force, expected):
    from swl_notes.audio.recorder import plan_capture

    plan = plan_capture(FakeDevice(supported), force_48k=force)
    assert (plan.rate, plan.channels, plan.decimated) == expected


def test_plan_capture_unsupported():
    from swl_notes.audio.recorder import plan_capture

    with pytest.raises(RuntimeError):
        plan_capture(FakeDevice({(44_100, 2)}))
