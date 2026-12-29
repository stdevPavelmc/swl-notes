# SPDX-License-Identifier: GPL-3.0-or-later
"""One version, written only in src/swl_notes/__init__.py (semantic versioning, see AGENTS.md)."""

import importlib.util
import re
import shutil
from pathlib import Path

import pytest

from swl_notes import __author__, __version__

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("stamp_version", ROOT / "docker/stamp_version.py")
stamp = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(stamp)


def test_version_is_semantic():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


def test_changelog_has_the_version_on_top():
    releases = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    assert releases[0] == __version__


def test_no_version_written_by_hand_elsewhere():
    """The man page and the README take the version from the build or not at all."""
    header = next(line for line in (ROOT / "data/swl-notes.1").read_text(encoding="utf-8").splitlines() if line.startswith(".TH"))
    # placeholders in the repository; inside the package build the copy is already stamped
    assert header.endswith('"@DATE@" "swl-notes @VERSION@" "User Commands"') or \
        f'"swl-notes {__version__}"' in header
    assert f"swl-notes_{__version__}" not in (ROOT / "README.md").read_text(encoding="utf-8")
    assert stamp.read_version((ROOT / "src/swl_notes/__init__.py").read_text(encoding="utf-8")) == __version__


def test_stamp_fills_the_packaging_files(tmp_path):
    for name in (stamp.INIT, stamp.CHANGELOG, stamp.MANPAGE, stamp.METAINFO):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    date = stamp.release_date((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), __version__)
    assert stamp.main(tmp_path) == __version__
    man = (tmp_path / stamp.MANPAGE).read_text(encoding="utf-8")
    assert "@" not in man.split("\n.SH")[0]  # no placeholder left in the header
    assert f'"swl-notes {__version__}"' in man
    metainfo = (tmp_path / stamp.METAINFO).read_text(encoding="utf-8")
    assert metainfo.count(f'<release version="{__version__}"') == 1
    assert stamp.main(tmp_path, f"{__version__}~dev7+gabc1234") == f"{__version__}~dev7+gabc1234"
    assert (tmp_path / stamp.METAINFO).read_text(encoding="utf-8") == metainfo  # stamping twice changes nothing
    assert date in metainfo


def test_stamp_a_new_version():
    meta = "<releases>\n    <release version=\"1.0.0\" date=\"2026-12-10\"/>\n  </releases>\n"
    new = stamp.stamp_metainfo(meta, "1.2.0", "2027-01-15")
    assert new.index('version="1.2.0" date="2027-01-15"') < new.index('version="1.0.0"')
    man = stamp.stamp_manpage('.TH SWL-NOTES 1 "@DATE@" "swl-notes @VERSION@"', "1.2.0", "2027-01-15")
    assert man == '.TH SWL-NOTES 1 "January 2027" "swl-notes 1.2.0"'
    assert stamp.release_date("## [1.2.0] - 2027-01-15\n", "1.2.0") == "2027-01-15"
    with pytest.raises(SystemExit):
        stamp.release_date("## [Unreleased]\n", "1.2.0")  # a release needs its CHANGELOG section
    with pytest.raises(SystemExit):
        stamp.deb_version("1.2.0", "1.1.0~dev3+gabc1234")  # a dev build of another version


def test_author_everywhere():
    assert "Pavel Milanes" in __author__
    for name in ("AUTHORS.md", "README.md", "data/swl-notes.1"):
        assert "Pavel Milanes, CO7WT" in (ROOT / name).read_text(encoding="utf-8"), name
