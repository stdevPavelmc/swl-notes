# SPDX-License-Identifier: GPL-3.0-or-later
"""One version everywhere (semantic versioning, see AGENTS.md)."""

import re
from pathlib import Path

from swl_notes import __author__, __version__

ROOT = Path(__file__).resolve().parent.parent


def test_version_is_semantic():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


def test_same_version_in_every_file():
    deb = re.match(r"swl-notes \(([^)]+)\)", (ROOT / "debian/changelog").read_text()).group(1)
    assert deb.split("~")[0] == __version__  # development packages are <version>~dev…
    releases = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", (ROOT / "CHANGELOG.md").read_text(), re.M)
    assert releases[0] == __version__
    metainfo = (ROOT / "data/io.github.stdevPavelmc.swl-notes.metainfo.xml").read_text()
    assert re.search(r'<release version="([^"]+)"', metainfo).group(1) == __version__
    assert f'"swl-notes {__version__}"' in (ROOT / "data/swl-notes.1").read_text()


def test_author_everywhere():
    assert "Pavel Milanes" in __author__
    for name in ("AUTHORS.md", "README.md", "data/swl-notes.1"):
        assert "Pavel Milanes, CO7WT" in (ROOT / name).read_text(), name
