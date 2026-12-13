"""Share a listening on social networks (IDEA.md §4.15).

No network lets a link preload images or files, so a share opens the network's post page with the
text filled in (Facebook: text on the clipboard) and prepares a folder with what to upload: an
info card, the images and other files, and a video of the recording (ffmpeg): a slideshow of the
card and the images, each shown for an equal share of the recording.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlencode

from swl_notes import system
from swl_notes.domain.formats import format_khz
from swl_notes.export.data import Entry, Operator
from swl_notes.export.report import detail_lines

X, FACEBOOK, REDDIT, BLUESKY, MASTODON = "x", "facebook", "reddit", "bluesky", "mastodon"
NETWORKS = (X, FACEBOOK, REDDIT, BLUESKY, MASTODON)
LIMITS = {X: 280, BLUESKY: 300, MASTODON: 500}  # characters of a post
HASHTAGS = "#SWL #shortwave #DX"
MASTODON_SETTING = "mastodon_server"
SHARE_DIR = "share"
VIDEO_SIZE = (1280, 720)
FFMPEG_TIMEOUT_S = 180


def _place(entry: Entry) -> str:
    loc = entry.location
    return ", ".join(p for p in (loc.city, loc.country) if p.strip()) if loc else ""


def post_title(entry: Entry, station_name: str = "") -> str:
    lst = entry.listening
    station = station_name or lst.station.strip() or "UNID"
    return f"{station} on {format_khz(lst.freq_hz)} kHz, {lst.created_utc:%Y-%m-%d %H%M} UTC"


def post_text(entry: Entry, operator: Operator, network: str, station_name: str = "") -> str:
    """A post that fits the network: short facts and hashtags; Reddit gets the whole report."""
    lst = entry.listening
    if network == REDDIT:
        body = ["Reception log:", "", *[f"    {line}" for line in detail_lines(entry)]]
        if lst.comments.strip():
            body += ["", lst.comments.strip()]
        sign = " ".join(p for p in (f"{operator.first_name} {operator.last_name}".strip(),
                                    operator.callsign.strip().upper()) if p)
        body += ["", f"73, {sign}" if sign else "73"]
        return "\n".join(body)
    station = station_name or lst.station.strip() or "an unidentified station"
    facts = [f"📻 Heard {station} on {format_khz(lst.freq_hz)} kHz"
             + (f" ({entry.band_label})" if entry.band_label else ""),
             f"{lst.created_utc:%Y-%m-%d %H:%M} UTC" + (f" · {lst.mode}" if lst.mode else "")
             + (f" · {lst.language.strip()}" if lst.language.strip() else "")
             + (f" · SINPO {lst.sinpo}" if lst.sinpo else "")]
    gear = " + ".join(p for p in (entry.radio or "", entry.antenna or "") if p)
    place = _place(entry)
    if gear or place:
        facts.append(" · ".join(p for p in (f"RX: {gear}" if gear else "", f"from {place}" if place else "") if p))
    limit = LIMITS.get(network, 2000)
    text = "\n".join(facts)
    comments = " ".join(lst.comments.split())
    tail = f"\n{HASHTAGS}"
    room = limit - len(text) - len(tail) - 1
    if comments and room > 20:
        text += "\n" + (comments if len(comments) <= room else comments[:room - 1].rstrip() + "…")
    return (text + tail)[:limit]


def share_url(network: str, text: str, title: str = "", mastodon_server: str = "") -> str:
    q = lambda v: quote(v, safe="")  # noqa: E731
    if network == X:
        return f"https://x.com/intent/post?text={q(text)}"
    if network == BLUESKY:
        return f"https://bsky.app/intent/compose?text={q(text)}"
    if network == MASTODON:
        server = mastodon_server.strip().removeprefix("https://").removeprefix("http://").strip("/")
        return f"https://{server}/share?text={q(text)}"
    if network == REDDIT:
        return "https://www.reddit.com/submit?" + urlencode({"selftext": "true", "title": title, "text": text},
                                                             quote_via=quote)
    if network == FACEBOOK:
        return "https://www.facebook.com/"  # its share link takes only a web page: text goes on the clipboard
    raise ValueError(network)


# -- the folder to upload from -----------------------------------------------------------------
@dataclass
class ShareKit:
    folder: Path
    images: list[Path] = field(default_factory=list)  # the first one is the post's picture
    video: Path | None = None
    files: list[Path] = field(default_factory=list)   # everything in the folder to upload
    video_error: str = ""


def audio_seconds(audio: Path, known: float | None = None, run: Callable = system.run,
                  ffprobe: str | None = None) -> float | None:
    """Length of the recording: from the file (soundfile, then ffprobe), else the stored one."""
    try:
        import soundfile

        info = soundfile.info(str(audio))
        if info.duration > 0:
            return float(info.duration)
    except Exception:  # noqa: BLE001, S110 - a format soundfile does not read: try ffprobe
        pass
    if ffprobe:
        try:
            done = run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                        str(audio)], capture_output=True, text=True, timeout=30)
            if done.returncode == 0 and float(done.stdout.strip()) > 0:
                return float(done.stdout.strip())
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    return float(known) if known and known > 0 else None


def slide_seconds(n: int, total: float | None) -> list[float]:
    """Equal time for each of ``n`` pictures over ``total`` seconds; the last runs on to the end.

    With an unknown length every picture gets 10 s and the last one stays until the audio ends.
    """
    each = max(total / n, 0.5) if total else 10.0
    return [each] * (n - 1) + [each + 1.0 if total else 24 * 3600.0]  # ``-shortest`` cuts it


def video_argv(images: list[Path], audio: Path, out: Path, seconds: list[float],
               ffmpeg: str = "ffmpeg") -> list[str]:
    """Slideshow of ``images`` (each for its ``seconds``) over ``audio``, 1280x720, ends with the audio."""
    w, h = VIDEO_SIZE
    argv = [ffmpeg, "-y", "-loglevel", "error"]
    for image, secs in zip(images, seconds, strict=True):
        argv += ["-loop", "1", "-framerate", "2", "-t", f"{secs:.3f}", "-i", str(image)]
    argv += ["-i", str(audio)]
    fit = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
           "setsar=1,fps=2,format=yuv420p")
    chains = [f"[{i}:v]{fit}[v{i}]" for i in range(len(images))]
    joined = "".join(f"[v{i}]" for i in range(len(images)))
    graph = ";".join(chains + [f"{joined}concat=n={len(images)}:v=1:a=0[v]"])
    return argv + ["-filter_complex", graph, "-map", "[v]", "-map", f"{len(images)}:a",
                   "-c:v", "libx264", "-tune", "stillimage", "-r", "2",
                   "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(out)]


def prepare(entry: Entry, data_dir: Path, make_card: Callable[[Path], None],
            run: Callable = system.run, which: Callable[[str], str | None] | None = None) -> ShareKit:
    """Fill ``share/L<id>/`` with the info card, copies of the attachments and the video.

    ``make_card(path)`` writes the PNG info card (Qt paints it). It comes first: the picture for the
    post and the video's first slide; the report's images follow, each for an equal time.
    """
    which = which or shutil.which
    lst = entry.listening
    folder = Path(data_dir) / SHARE_DIR / f"L{lst.id:06d}"
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    kit = ShareKit(folder)
    card = folder / f"L{lst.id:06d}_card.png"
    make_card(card)
    if card.is_file():
        kit.images.append(card)
    audio, known = None, None
    for att in entry.attachments:
        src = Path(data_dir) / att.rel_path
        if not src.is_file():
            continue
        if att.kind == "audio":
            if audio is None:
                audio, known = src, att.duration_s
            continue  # shared as the video (networks do not take audio files)
        dst = folder / src.name
        shutil.copy2(src, dst)
        (kit.images if att.kind == "image" else kit.files).append(dst)
    if audio is not None and kit.images:
        ffmpeg = which("ffmpeg")
        if ffmpeg is None:
            kit.video_error = "ffmpeg not found"
        else:
            out = folder / f"{audio.stem}.mp4"
            seconds = slide_seconds(len(kit.images), audio_seconds(audio, known, run, which("ffprobe")))
            try:
                done = run(video_argv(kit.images, audio, out, seconds, ffmpeg), capture_output=True,
                           text=True, timeout=FFMPEG_TIMEOUT_S)
                if done.returncode == 0 and out.is_file():
                    kit.video = out
                else:
                    last = (done.stderr or "").strip().splitlines()
                    kit.video_error = last[-1] if last else f"ffmpeg exit {done.returncode}"
            except (OSError, subprocess.TimeoutExpired) as exc:
                kit.video_error = str(exc)
    kit.files = kit.images + ([kit.video] if kit.video else []) + kit.files
    return kit
