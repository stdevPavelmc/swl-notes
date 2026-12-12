# SPDX-License-Identifier: GPL-3.0-or-later
"""Sharing a listening on social networks (IDEA.md §4.15)."""

import shutil
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest
import soundfile
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from swl_notes.db.store import Attachment
from swl_notes.export import share
from swl_notes.export.data import Operator
from swl_notes.ui.share_card import paint_card
from tests.test_station_book import _entry, env  # noqa: F401
from tests.test_ui import fill

OP = Operator("Pavel", "Milanes", "co7wt")


def test_post_texts_fit(tmp_path):
    entry = _entry(tmp_path)
    entry.listening.comments = "Folk music " * 60
    for network in (share.X, share.BLUESKY, share.MASTODON):
        text = share.post_text(entry, OP, network, "Radio Romania International")
        assert len(text) <= share.LIMITS[network], network
        assert text.startswith("📻 Heard Radio Romania International on 9610 kHz (31 m)")
        assert "SINPO 45444" in text and text.endswith(share.HASHTAGS) and "…" in text
    reddit = share.post_text(entry, OP, share.REDDIT)
    assert "    SINPO:      45444" in reddit and reddit.endswith("73, Pavel Milanes CO7WT")
    assert share.post_title(entry) == "RRI on 9610 kHz, 2026-12-10 2113 UTC"


def test_share_urls():
    assert share.share_url(share.X, "a & b #SWL") == "https://x.com/intent/post?text=a%20%26%20b%20%23SWL"
    assert share.share_url(share.BLUESKY, "hi").startswith("https://bsky.app/intent/compose?text=hi")
    assert share.share_url(share.MASTODON, "hi", mastodon_server="https://mastodon.radio/") == \
        "https://mastodon.radio/share?text=hi"
    reddit = urlsplit(share.share_url(share.REDDIT, "line 1\nline 2", "RRI on 9610 kHz"))
    assert reddit.netloc == "www.reddit.com" and parse_qs(reddit.query) == {
        "selftext": ["true"], "title": ["RRI on 9610 kHz"], "text": ["line 1\nline 2"]}
    assert share.share_url(share.FACEBOOK, "x") == "https://www.facebook.com/"


def _with_media(tmp_path, images=(), seconds=1.5):
    entry = _entry(tmp_path)
    rate = 24000
    t = np.arange(int(rate * seconds)) / rate
    soundfile.write(str(tmp_path / "rec.flac"), (np.sin(2 * np.pi * 440 * t) * 8000).astype(np.int16), rate)
    when = entry.listening.created_utc
    for i, color in enumerate(images):
        img = QImage(640, 480, QImage.Format.Format_RGB32)
        img.fill(color)
        img.save(str(tmp_path / f"shot{i + 1}.png"))
        entry.attachments.append(Attachment(10 + i, 1, "image", f"shot{i + 1}.png", when, None, None))
    (tmp_path / "log.txt").write_text("x")
    entry.attachments.append(Attachment(3, 1, "file", "log.txt", when, None, None))
    return entry


def _card(entry):
    return lambda p: paint_card(p, entry, OP, "Radio Romania International")


def test_slide_seconds():
    assert share.slide_seconds(3, 9.0) == [3.0, 3.0, 4.0]  # the last runs on; -shortest ends it
    assert share.slide_seconds(1, 6.0) == [7.0]
    assert share.slide_seconds(2, None) == [10.0, 24 * 3600.0]  # unknown length: the last stays
    assert share.slide_seconds(4, 1.0) == [0.5, 0.5, 0.5, 1.5]


def test_video_argv_is_a_slideshow(tmp_path):
    argv = share.video_argv([tmp_path / "card.png", tmp_path / "a.png"], tmp_path / "rec.flac",
                            tmp_path / "rec.mp4", [2.0, 3.0])
    assert argv[argv.index("-t") + 1] == "2.000" and argv.count("-loop") == 2
    graph = argv[argv.index("-filter_complex") + 1]
    assert "[v0][v1]concat=n=2:v=1:a=0[v]" in graph
    assert argv[argv.index("-map", argv.index("-map") + 1) + 1] == "2:a"  # the audio is the third input
    assert "-shortest" in argv and not any("http" in a for a in argv)


def test_audio_seconds_from_the_record_or_the_file(tmp_path):
    _with_media(tmp_path, seconds=2.0)
    assert share.audio_seconds(tmp_path / "rec.flac", 7.5) == pytest.approx(2.0)  # the file wins
    (tmp_path / "odd.bin").write_bytes(b"junk")
    assert share.audio_seconds(tmp_path / "odd.bin") is None
    assert share.audio_seconds(tmp_path / "odd.bin", 7.5) == 7.5  # unreadable: the stored length


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_prepare_makes_slideshow_with_card_first(qapp, tmp_path):
    entry = _with_media(tmp_path, images=(0x2266cc, 0xcc3311), seconds=6.0)
    entry.attachments[0] = replace(entry.attachments[0], duration_s=1.0)  # a wrong stored length: the file wins
    kit = share.prepare(entry, tmp_path, _card(entry))
    assert kit.folder == tmp_path / "share" / "L000001"
    assert [p.name for p in kit.images] == ["L000001_card.png", "shot1.png", "shot2.png"]
    assert [p.name for p in kit.files] == ["L000001_card.png", "shot1.png", "shot2.png", "rec.mp4", "log.txt"]
    assert kit.video_error == ""
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
                            "-of", "csv=p=0", str(kit.video)], capture_output=True, text=True)
    assert "video,1280,720" in probe.stdout and "audio" in probe.stdout
    length = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                             str(kit.video)], capture_output=True, text=True)
    assert float(length.stdout) == pytest.approx(6.0, abs=0.6)  # as long as the recording

    def frame(at):  # the picture in the middle of the video at ``at`` seconds
        png = tmp_path / f"f{at}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(at), "-i", str(kit.video), "-frames:v", "1",
                        str(png)], check=True)
        return QImage(str(png)).pixelColor(640, 360)

    def near(color, rgb):
        return all(abs(a - b) < 40 for a, b in zip(color.getRgb()[:3], rgb, strict=False))

    first, second, third = frame(1), frame(3), frame(5)  # 2 s each
    assert near(second, (0x22, 0x66, 0xcc)) and near(third, (0xcc, 0x33, 0x11))
    assert not near(first, (0x22, 0x66, 0xcc)) and not near(first, (0xcc, 0x33, 0x11))  # the card
    again = share.prepare(entry, tmp_path, _card(entry))  # rebuilt, not piled up
    assert sorted(p.name for p in again.folder.iterdir()) == \
        ["L000001_card.png", "log.txt", "rec.mp4", "shot1.png", "shot2.png"]


def test_prepare_card_and_no_ffmpeg(qapp, tmp_path):
    entry = _with_media(tmp_path)
    kit = share.prepare(entry, tmp_path, _card(entry), which=lambda _: None)
    assert [p.name for p in kit.images] == ["L000001_card.png"]
    assert QImage(str(kit.images[0])).size().toTuple() == share.VIDEO_SIZE
    assert kit.video is None and kit.video_error == "ffmpeg not found"


def test_share_buttons(env, monkeypatch):  # noqa: F811
    window, store = env
    area = window.panel.attachments
    assert list(area.share_buttons) == list(share.NETWORKS)
    assert not any(b.isEnabled() for b in area.share_buttons.values())
    fill(window, "9610", station="RRI", comments="Folk music")
    assert window.save()
    assert all(b.isEnabled() for b in area.share_buttons.values())

    opened = []
    monkeypatch.setattr(window, "open_url", lambda url: opened.append(url.toString()) or True)
    monkeypatch.setattr(share.shutil, "which", lambda name: None)  # no video in this test
    kit = window.share_report(share.X)
    assert opened[0].startswith("https://x.com/intent/post?text=")
    assert opened[1] == kit.folder.as_uri() or opened[1].endswith(kit.folder.name)
    assert not QApplication.clipboard().image().isNull()  # the card, ready for Ctrl+V
    assert "Folk music" in (kit.folder / "post.txt").read_text()

    window.share_report(share.FACEBOOK)
    assert "RRI" in QApplication.clipboard().mimeData().text()

    monkeypatch.setattr(window, "ask_mastodon_server", lambda: "")
    opened.clear()
    assert window.share_report(share.MASTODON) is None and opened == []
    monkeypatch.setattr(window, "ask_mastodon_server", lambda: "mastodon.radio")
    window.share_report(share.MASTODON)
    assert opened[0].startswith("https://mastodon.radio/share?text=")
    assert store.get_setting(share.MASTODON_SETTING, "") == "mastodon.radio"
    QApplication.clipboard().clear()  # offscreen Qt crashes at exit if it still owns clipboard data
