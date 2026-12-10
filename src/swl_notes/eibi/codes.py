# SPDX-License-Identifier: GPL-3.0-or-later
"""EiBi codes: languages, countries and target areas, read from EiBi's README.TXT (section D)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# EiBi language code → the app's language list (IDEA.md §4.7), in English (translated by the UI).
APP_LANGUAGES = {
    "S": "Spanish", "E": "English", "P": "Portuguese", "F": "French", "A": "Arabic", "M": "Chinese (Mandarin)",
    "R": "Russian", "D": "German", "K": "Korean", "J": "Japanese",
}
# Pseudo-languages that say what the signal is.
MODE_HINTS = {"-CW": "CW"}


@dataclass
class Codes:
    languages: dict[str, str] = field(default_factory=dict)
    countries: dict[str, str] = field(default_factory=dict)
    targets: dict[str, str] = field(default_factory=dict)

    def language_name(self, code: str) -> str:
        """English name of an EiBi language code ("CR" → "Creole"), or the code itself."""
        return self.languages.get(code, code)


def _clean_language(text: str) -> str:
    name = re.split(r"[:(\[]", text, maxsplit=1)[0]
    return re.sub(r"\s{2,}.*$", "", name).strip().rstrip(",;")


def parse_readme(text: str) -> Codes:
    codes = Codes()
    section = None
    for line in text.splitlines():
        head = line.strip()
        if re.fullmatch(r"I\)\s+Language codes\.", head):
            section = "lang"
            continue
        if re.fullmatch(r"II\)\s+Country codes\.", head):
            section = "country"
            continue
        if re.fullmatch(r"III\)\s+Target-area codes\.", head):
            section = "target"
            continue
        if re.fullmatch(r"IV\)\s+Transmitter.site codes\.", head) or re.match(r"^[E-Z]\) ", line):
            section = None
            continue
        if section is None or not line.startswith("   ") or not head:
            continue
        if section == "lang":
            m = re.match(r"^\s{3}(\S{1,4})\s{2,}(.+)$", line)
            if m:
                codes.languages.setdefault(m.group(1), _clean_language(m.group(2)))
        elif section == "country":
            m = re.match(r"^\s{3}([A-Z0-9*]{1,4})\s+(\S.*)$", line)
            if m:
                codes.countries.setdefault(m.group(1).rstrip("*"), m.group(2).strip())
        else:
            m = re.match(r"^\s{3}(\S{2,4})\s+-\s+(.+)$", line)
            if m:
                codes.targets.setdefault(m.group(1), m.group(2).strip())
    return codes


def load_readme(path: Path) -> Codes:
    try:
        return parse_readme(Path(path).read_bytes().decode("latin-1"))
    except OSError:
        return Codes()
