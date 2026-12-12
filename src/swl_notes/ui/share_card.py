"""A picture for a shared report that has no image (IDEA.md §4.15): station, kHz, time and signal."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter

from swl_notes.cat.levels import format_s_meter
from swl_notes.domain.formats import format_khz
from swl_notes.export.data import Entry, Operator
from swl_notes.export.share import VIDEO_SIZE

BACKGROUND = "#10202f"
ACCENT = "#ffb347"  # the LED display's amber
TEXT = "#f2f2f2"
DIM = "#9fb3c8"


def _font(size: int, bold: bool = False) -> QFont:
    font = QFont()
    font.setPixelSize(size)
    font.setBold(bold)
    return font


def paint_card(path: Path, entry: Entry, operator: Operator, station_name: str = "") -> None:
    w, h = VIDEO_SIZE
    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(QColor(BACKGROUND))
    lst = entry.listening
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    flags = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap

    def text(y: int, height: int, value: str, size: int, color: str, bold: bool = False) -> None:
        p.setFont(_font(size, bold))
        p.setPen(QColor(color))
        p.drawText(QRect(60, y, w - 120, height), flags, value)

    text(50, 60, "SHORTWAVE LISTENING", 30, DIM, True)
    text(120, 130, station_name or lst.station.strip() or "UNID", 64, TEXT, True)
    text(260, 150, f"{format_khz(lst.freq_hz)} kHz", 120, ACCENT, True)
    line = f"{lst.created_utc:%Y-%m-%d  %H:%M} UTC" + (f"  ·  {lst.mode}" if lst.mode else "")
    text(420, 60, line, 40, TEXT)
    signal = []
    if lst.sinpo:
        signal.append(f"SINPO {lst.sinpo}")
    if lst.s_avg_db is not None:
        signal.append(format_s_meter(lst.s_avg_db))
    if lst.language.strip():
        signal.append(lst.language.strip())
    if signal:
        text(485, 55, "  ·  ".join(signal), 36, DIM)
    who = " ".join(x for x in (f"{operator.first_name} {operator.last_name}".strip(),
                               operator.callsign.strip().upper()) if x)
    place = ", ".join(x for x in ((entry.location.city, entry.location.country) if entry.location else ())
                      if x.strip())
    footer = "  ·  ".join(x for x in (who, place) if x)
    if footer:
        text(600, 60, footer, 32, DIM)
    p.end()
    image.save(str(path), "PNG")
