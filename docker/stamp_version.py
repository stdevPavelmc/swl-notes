# SPDX-License-Identifier: GPL-3.0-or-later
"""Fill in the version where packaging needs it, from the single source.

The version is written in one place only: ``__version__`` in ``src/swl_notes/__init__.py``. Its
release date comes from the ``## [x.y.z] - YYYY-MM-DD`` section of ``CHANGELOG.md``. The build runs
this script on its copy of the tree (see build-deb.sh); the repository itself is never changed:

- ``data/swl-notes.1``: ``@VERSION@`` and ``@DATE@`` in the header;
- ``data/*.metainfo.xml``: a ``<release>`` for the version if it has none yet.

It prints the Debian package version: ``DEB_VERSION`` when given (development builds,
``<version>~dev<n>+g<commit>``), otherwise ``__version__``. build-deb.sh adds that entry on top of
``debian/changelog`` when it is not already there.

Usage: python3 docker/stamp_version.py [DEB_VERSION]
"""

from __future__ import annotations

import datetime
import re
import sys
from pathlib import Path

INIT = "src/swl_notes/__init__.py"
CHANGELOG = "CHANGELOG.md"
MANPAGE = "data/swl-notes.1"
METAINFO = "data/io.github.stdevPavelmc.swl-notes.metainfo.xml"


def read_version(init_text: str) -> str:
    match = re.search(r'^__version__ = "(\d+\.\d+\.\d+)"', init_text, re.M)
    if not match:
        raise SystemExit(f"{INIT}: no __version__ = \"MAJOR.MINOR.PATCH\" line")
    return match.group(1)


def release_date(changelog_text: str, version: str) -> str:
    match = re.search(rf"^## \[{re.escape(version)}\] - (\d{{4}}-\d{{2}}-\d{{2}})", changelog_text, re.M)
    if not match:
        raise SystemExit(f"{CHANGELOG}: no '## [{version}] - YYYY-MM-DD' section")
    return match.group(1)


def stamp_manpage(text: str, version: str, date: str) -> str:
    month = datetime.date.fromisoformat(date).strftime("%B %Y")  # the build runs with LANG=C.UTF-8
    return text.replace("@VERSION@", version).replace("@DATE@", month)


def stamp_metainfo(text: str, version: str, date: str) -> str:
    if f'<release version="{version}"' in text:
        return text  # this release is already described (by hand, with its notes)
    release = f'    <release version="{version}" date="{date}"/>\n'
    return re.sub(r"(<releases>\n)", lambda m: m.group(1) + release, text, count=1)


def deb_version(version: str, requested: str = "") -> str:
    if not requested:
        return version
    if requested.split("~")[0] != version:
        raise SystemExit(f"DEB_VERSION {requested} does not start with __version__ {version}")
    return requested


def main(root: Path, requested: str = "") -> str:
    version = read_version((root / INIT).read_text(encoding="utf-8"))
    date = release_date((root / CHANGELOG).read_text(encoding="utf-8"), version)
    for name, stamp in ((MANPAGE, stamp_manpage), (METAINFO, stamp_metainfo)):
        path = root / name
        path.write_text(stamp(path.read_text(encoding="utf-8"), version, date), encoding="utf-8")
    return deb_version(version, requested)


if __name__ == "__main__":
    print(main(Path.cwd(), sys.argv[1] if len(sys.argv) > 1 else ""))
