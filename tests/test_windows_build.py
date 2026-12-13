# SPDX-License-Identifier: GPL-3.0-or-later
"""The Windows build scripts (windows/): bundled-program fetching, icon, version, installer script.

Everything here runs on Linux with local files only (file:// URLs, no network).
"""

import hashlib
import importlib.util
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "windows" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "windows"))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(ROOT / "windows"))
    return module


fetch_deps = _load("fetch_deps")
build = _load("build")


def _zip(path: Path, files: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return path


def _deps(tmp_path, **entries) -> Path:
    path = tmp_path / "deps.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def _dep(archive: Path, need, copy="need", **extra):
    return {"version": "1.0", "url": archive.as_uri(), "sha256": "", "checksums": "", "need": need,
            "copy": copy, "source": "https://example.invalid/src", "license": "Test licence", **extra}


@pytest.fixture
def hamlib_zip(tmp_path):
    return _zip(tmp_path / "hamlib-w64-9.9.zip", {
        "hamlib-w64-9.9/bin/rigctld.exe": b"MZ rigctld",
        "hamlib-w64-9.9/bin/rigctl.exe": b"MZ rigctl",
        "hamlib-w64-9.9/bin/libhamlib-4.dll": b"MZ dll",
        "hamlib-w64-9.9/lib/msvc/libhamlib-4.lib": b"lib",
        "hamlib-w64-9.9/COPYING.LIB": b"LGPL",
        "hamlib-w64-9.9/README.w64-bin.txt": b"readme",
        "hamlib-w64-9.9/doc/hamlib.html": b"doc",
    })


def test_fetch_hamlib_folder_with_dlls_and_licences(tmp_path, hamlib_zip, capsys):
    deps = _deps(tmp_path, hamlib=_dep(hamlib_zip, ["rigctld.exe", "rigctl.exe"], copy="folder"))
    out = tmp_path / "out"
    summary = fetch_deps.fetch(["hamlib"], out, tmp_path / "cache", deps)
    assert summary["hamlib"]["files"] == [
        "hamlib/COPYING.LIB", "hamlib/README.w64-bin.txt",
        "hamlib/bin/libhamlib-4.dll", "hamlib/bin/rigctl.exe", "hamlib/bin/rigctld.exe"]
    assert "::warning::hamlib" in capsys.readouterr().out  # not pinned: the hash is printed
    source = (out / "hamlib" / "SOURCE.txt").read_text(encoding="utf-8")
    assert summary["hamlib"]["sha256"] in source and "Test licence" in source


def test_fetch_ffmpeg_only_the_needed_programs(tmp_path):
    archive = _zip(tmp_path / "ffmpeg-win64.zip", {
        "ffmpeg-n8.1/bin/ffmpeg.exe": b"MZ ffmpeg", "ffmpeg-n8.1/bin/ffprobe.exe": b"MZ ffprobe",
        "ffmpeg-n8.1/bin/ffplay.exe": b"MZ ffplay", "ffmpeg-n8.1/LICENSE.txt": b"GPL"})
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    sums = tmp_path / "checksums.sha256"
    sums.write_text(f"{'0' * 64}  other.zip\n{digest}  ffmpeg-win64.zip\n", encoding="utf-8")
    deps = _deps(tmp_path, ffmpeg=_dep(archive, ["ffmpeg.exe", "ffprobe.exe"], checksums=sums.as_uri()))
    summary = fetch_deps.fetch(["ffmpeg"], tmp_path / "out", tmp_path / "cache", deps)
    assert summary["ffmpeg"]["files"] == ["ffmpeg/LICENSE.txt", "ffmpeg/bin/ffmpeg.exe", "ffmpeg/bin/ffprobe.exe"]


def test_fetch_rejects_a_wrong_hash(tmp_path, hamlib_zip):
    deps = _deps(tmp_path, hamlib=_dep(hamlib_zip, ["rigctld.exe"], sha256="ab" * 32))
    with pytest.raises(SystemExit, match="sha256"):
        fetch_deps.fetch(["hamlib"], tmp_path / "out", tmp_path / "cache", deps)
    assert not (tmp_path / "cache" / hamlib_zip.name).exists()  # the bad download is not kept


def test_fetch_needs_every_program(tmp_path, hamlib_zip):
    deps = _deps(tmp_path, hamlib=_dep(hamlib_zip, ["rigctld.exe", "rotctld.exe"]))
    with pytest.raises(SystemExit, match="rotctld.exe"):
        fetch_deps.fetch(["hamlib"], tmp_path / "out", tmp_path / "cache", deps)


def test_deps_json_is_complete():
    deps = json.loads((ROOT / "windows" / "deps.json").read_text(encoding="utf-8"))
    assert {"rigctld.exe", "rigctl.exe"} <= set(deps["hamlib"]["need"])
    assert "ffmpeg.exe" in deps["ffmpeg"]["need"]
    assert {"es_ES.dic", "es_ES.aff"} <= set(deps["spanish_dictionary"]["need"])
    assert set(fetch_deps.DEFAULT_NAMES) == {k for k in deps if not k.startswith("_")}
    for name in fetch_deps.DEFAULT_NAMES:
        dep = deps[name]
        assert dep["url"].startswith("https://") and dep["version"] in dep["url"]
        assert dep["source"] and dep["license"] and dep["copy"] in ("folder", "need")
        assert not dep["sha256"] or re.fullmatch(r"[0-9a-f]{64}", dep["sha256"])


def test_version_numbers_and_names():
    from swl_notes import __version__

    assert build.app_version() == __version__
    assert build.numeric_version("1.2.0", 57) == "1.2.0.57"
    assert build.artifact_names("2.0.0") == ("swl-notes-2.0.0-windows-x64-setup",
                                             "swl-notes-2.0.0-windows-x64-portable.zip")


def test_version_resource(tmp_path):
    text = build.version_file(tmp_path / "v.txt", "2.0.0", "2.0.0.7").read_text(encoding="utf-8")
    assert "filevers=(2, 0, 0, 7)" in text and "StringStruct('ProductVersion', '2.0.0')" in text
    compile(text, "v.txt", "eval")  # PyInstaller evaluates it as Python


def test_icon_has_every_size(tmp_path):
    pytest.importorskip("PySide6.QtSvg")
    ico = build.write_ico(ROOT / "data" / "swl-notes.svg", tmp_path / "app.ico")
    data = ico.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind, count) == (0, 1, len(build.ICON_SIZES))
    sizes = [struct.unpack_from("<B", data, 6 + 16 * i)[0] or 256 for i in range(count)]
    assert sizes == list(build.ICON_SIZES)
    first_offset = struct.unpack_from("<I", data, 6 + 12)[0]
    assert data[first_offset:first_offset + 8] == b"\x89PNG\r\n\x1a\n"


def test_portable_zip(tmp_path):
    app = tmp_path / "swl-notes"
    (app / "_internal").mkdir(parents=True)
    (app / "swl-notes.exe").write_bytes(b"MZ")
    (app / "_internal" / "python312.dll").write_bytes(b"MZ")
    out = build.portable_zip(app, tmp_path / "p.zip")
    names = zipfile.ZipFile(out).namelist()
    assert sorted(names) == ["SWL Notes/_internal/python312.dll", "SWL Notes/portable.txt", "SWL Notes/swl-notes.exe"]


def test_installer_script_updates_in_place():
    iss = (ROOT / "windows" / "swl-notes.iss").read_text(encoding="utf-8")
    app_id = re.search(r"^AppId=\{\{([0-9A-F-]{36})\}", iss, re.M)
    assert app_id, "a fixed AppId is how an update finds the installed version"
    for line in ("PrivilegesRequired=lowest", "CloseApplications=yes", "UsePreviousAppDir=yes",
                 'Name: "{app}\\_internal"', f'Filename: "{{app}}\\{build.EXE_NAME}.exe"'):
        assert line in iss, line


def test_fetch_dictionary_into_hunspell_and_install(tmp_path):
    archive = _zip(tmp_path / "es_ES.oxt", {
        "es_ES.dic": b"2\nhola\nradio\n", "es_ES.aff": b"SET UTF-8\n", "GPLv3.txt": b"GPL",
        "description.xml": b"<x/>", "META-INF/manifest.xml": b"<m/>"})
    deps = _deps(tmp_path, spanish_dictionary=_dep(archive, ["es_ES.dic", "es_ES.aff"], into="hunspell"))
    out = tmp_path / "out"
    summary = fetch_deps.fetch(["spanish_dictionary"], out, tmp_path / "cache", deps)
    assert summary["spanish_dictionary"]["files"] == [
        "spanish_dictionary/GPLv3.txt", "spanish_dictionary/hunspell/es_ES.aff",
        "spanish_dictionary/hunspell/es_ES.dic"]
    package = tmp_path / "enchant"  # pyenchant's Windows layout
    shipped = package / "data" / "mingw64" / "share" / "enchant" / "hunspell"
    shipped.mkdir(parents=True)
    (shipped / "en_US.dic").write_text("1\nradio\n")
    assert fetch_deps.install_hunspell(out / "spanish_dictionary" / "hunspell", package) == shipped
    assert sorted(p.name for p in shipped.iterdir()) == ["en_US.dic", "es_ES.aff", "es_ES.dic"]
    with pytest.raises(SystemExit):
        fetch_deps.install_hunspell(out / "spanish_dictionary" / "hunspell", tmp_path / "empty")

