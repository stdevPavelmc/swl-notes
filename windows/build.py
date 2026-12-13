# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the Windows installer and the portable .zip (runs on Windows, see windows.yml).

    python windows/build.py [--label 1.2.0-dev7+gabc1234] [--build-number 7]

Steps: compile the translations, make the .ico, freeze the app with PyInstaller (one folder),
add the bundled hamlib and ffmpeg (fetch_deps.py), then write

    build/windows/out/swl-notes-<label>-windows-x64-setup.exe     (Inno Setup, updates in place)
    build/windows/out/swl-notes-<label>-windows-x64-portable.zip  (data folder next to the exe)

The version comes only from ``src/swl_notes/__init__.py``; ``--label`` only names development
builds (default: the version).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build" / "windows"
APP_FOLDER = "SWL Notes"  # the folder in the .zip and under Program Files
EXE_NAME = "swl-notes"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
DOCS = ("LICENSE", "AUTHORS.md", "README.md", "CHANGELOG.md")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_deps  # noqa: E402


def app_version() -> str:
    text = (ROOT / "src" / "swl_notes" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'^__version__ = "(\d+\.\d+\.\d+)"', text, re.M).group(1)


def numeric_version(version: str, build_number: int = 0) -> str:
    """Windows file versions are four numbers: ``1.2.0`` → ``1.2.0.<build>``."""
    return f"{version}.{build_number}"


def artifact_names(label: str) -> tuple[str, str]:
    base = f"swl-notes-{label}-windows-x64"
    return f"{base}-setup", f"{base}-portable.zip"


def write_ico(svg: Path, ico: Path, sizes: tuple[int, ...] = ICON_SIZES) -> Path:
    """Render the SVG icon to a multi-size .ico (PNG entries, Windows Vista and later)."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    _app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841 - needed to paint
    renderer = QSvgRenderer(str(svg))
    if not renderer.isValid():
        raise SystemExit(f"cannot read {svg}")
    pngs = []
    for size in sizes:
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        pngs.append((size, bytes(data)))
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = len(header) + 16 * len(pngs)
    entries, blobs = b"", b""
    for size, png in pngs:
        dim = 0 if size >= 256 else size  # 0 means 256
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(blobs))
        blobs += png
    ico.parent.mkdir(parents=True, exist_ok=True)
    ico.write_bytes(header + entries + blobs)
    return ico


def version_file(path: Path, version: str, numeric: str) -> Path:
    """PyInstaller's version resource (Properties → Details of swl-notes.exe)."""
    nums = tuple(int(n) for n in numeric.split("."))
    from swl_notes import __author__, __url__  # noqa: PLC0415

    path.write_text(f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', '{__author__}'),
      StringStruct('FileDescription', 'SWL Notes — shortwave listening logbook'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', '{EXE_NAME}'),
      StringStruct('LegalCopyright', 'GPL-3.0-or-later'),
      StringStruct('OriginalFilename', '{EXE_NAME}.exe'),
      StringStruct('ProductName', 'SWL Notes'),
      StringStruct('ProductVersion', '{version}'),
      StringStruct('Comments', '{__url__}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", encoding="utf-8")
    return path


def run(argv: list[str], **kwargs) -> None:
    print("+", " ".join(str(a) for a in argv), flush=True)
    subprocess.run([str(a) for a in argv], check=True, **kwargs)


def compile_translations() -> None:
    out = ROOT / "src" / "swl_notes" / "i18n"
    out.mkdir(exist_ok=True)
    lrelease = shutil.which("pyside6-lrelease") or "pyside6-lrelease"
    for ts in sorted((ROOT / "translations").glob("*.ts")):
        run([lrelease, "-silent", ts, "-qm", out / f"{ts.stem}.qm"])


def freeze(ico: Path, version_txt: Path) -> Path:
    sep = os.pathsep
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
         "--name", EXE_NAME, "--icon", ico, "--version-file", version_txt,
         "--paths", ROOT / "src",
         "--add-data", f"{ROOT / 'src' / 'swl_notes' / 'i18n'}{sep}swl_notes/i18n",
         "--add-data", f"{ROOT / 'data' / 'swl-notes.svg'}{sep}data",
         "--collect-all", "enchant",
         "--collect-submodules", "swl_notes",
         "--distpath", BUILD / "dist", "--workpath", BUILD / "work", "--specpath", BUILD,
         Path(__file__).resolve().parent / "launcher.py"])
    return BUILD / "dist" / EXE_NAME


def assemble(app: Path, deps: Path) -> None:
    for name in ("hamlib", "ffmpeg"):
        shutil.copytree(deps / name, app / name, dirs_exist_ok=True)
    # Spanish spelling: next to pyenchant's own dictionaries; its licences in licenses\spanish_dictionary
    fetch_deps.install_hunspell(deps / "spanish_dictionary" / "hunspell", app / "_internal" / "enchant")
    licences = app / "licenses" / "spanish_dictionary"
    licences.mkdir(parents=True, exist_ok=True)
    for path in (deps / "spanish_dictionary").glob("*.*"):
        shutil.copy2(path, licences / path.name)
    for doc in DOCS:
        shutil.copy2(ROOT / doc, app / (doc if "." in doc else f"{doc}.txt"))


def portable_zip(app: Path, out: Path) -> Path:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(app.rglob("*")):
            if path.is_file():
                zf.write(path, f"{APP_FOLDER}/{path.relative_to(app).as_posix()}")
        zf.writestr(f"{APP_FOLDER}/portable.txt",
                    "This copy of SWL Notes is portable: its data folder is the 'data' folder next to\n"
                    "swl-notes.exe. Delete this file to use %LOCALAPPDATA%\\swl-notes instead.\n")
    return out


def installer(app: Path, out_dir: Path, base_name: str, version: str, numeric: str, ico: Path) -> Path:
    iscc = shutil.which("iscc") or r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    run([iscc, "/Q", f"/DAppVersion={version}", f"/DNumericVersion={numeric}", f"/DSourceDir={app}",
         f"/DOutputDir={out_dir}", f"/DOutputBase={base_name}", f"/DIconFile={ico}", f"/DRepoDir={ROOT}",
         Path(__file__).resolve().parent / "swl-notes.iss"])
    return out_dir / f"{base_name}.exe"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Windows installer and portable .zip.")
    parser.add_argument("--label", help="name of the files (default: the version)")
    parser.add_argument("--build-number", type=int, default=0, help="fourth number of the file version")
    parser.add_argument("--skip-installer", action="store_true", help="only the portable .zip")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(ROOT / "src"))
    version = app_version()
    label = args.label or version
    numeric = numeric_version(version, args.build_number)
    setup_base, zip_name = artifact_names(label)
    out = BUILD / "out"
    shutil.rmtree(BUILD / "dist", ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)

    compile_translations()
    ico = write_ico(ROOT / "data" / "swl-notes.svg", BUILD / "swl-notes.ico")
    version_txt = version_file(BUILD / "version_info.txt", version, numeric)
    fetch_deps.fetch(fetch_deps.DEFAULT_NAMES, BUILD / "deps", BUILD / "cache")
    app = freeze(ico, version_txt)
    assemble(app, BUILD / "deps")
    print("portable:", portable_zip(app, out / zip_name))
    if not args.skip_installer:
        print("installer:", installer(app, out, setup_base, version, numeric, ico))
    return 0


if __name__ == "__main__":
    sys.exit(main())
