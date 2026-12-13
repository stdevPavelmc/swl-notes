# SPDX-License-Identifier: GPL-3.0-or-later
"""Download, verify and unpack the programs the Windows build bundles (windows/deps.json).

    python windows/fetch_deps.py --out build/windows/deps [--cache build/windows/cache]

Result::

    <out>/hamlib/bin/rigctld.exe, rigctl.exe, *.dll   + licence files and SOURCE.txt
    <out>/ffmpeg/bin/ffmpeg.exe, ffprobe.exe          + LICENSE.txt and SOURCE.txt
    <out>/spanish_dictionary/hunspell/es_ES.dic, .aff  + licences and SOURCE.txt

Each archive is checked against its pinned SHA-256 (deps.json), else against the upstream
checksum file; with neither, the hash is printed (a GitHub warning) so it can be pinned.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
LICENSE_PREFIXES = ("copying", "license", "licence", "readme", "authors", "news", "gpl", "lgpl", "mpl")
DEFAULT_NAMES = ["hamlib", "ffmpeg", "spanish_dictionary"]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, dest: Path) -> Path:
    if dest.is_file() and dest.stat().st_size > 0:
        return dest  # cached
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "swl-notes-windows-build"})
    with urllib.request.urlopen(request, timeout=300) as response, tmp.open("wb") as fh:  # noqa: S310
        shutil.copyfileobj(response, fh)
    tmp.replace(dest)
    return dest


def expected_hash(dep: dict, filename: str, cache: Path) -> str | None:
    if dep.get("sha256"):
        return dep["sha256"].lower()
    if dep.get("checksums"):
        sums = download(dep["checksums"], cache / f"{filename}.checksums")
        for line in sums.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[-1].lstrip("*").split("/")[-1] == filename:
                return parts[0].lower()
        raise SystemExit(f"{filename}: not listed in {dep['checksums']}")
    return None


def verify(name: str, dep: dict, archive: Path, cache: Path) -> str:
    actual = sha256(archive)
    wanted = expected_hash(dep, archive.name, cache)
    if wanted is None:
        print(f"::warning::{name} {archive.name} is not pinned: sha256 {actual} (add it to windows/deps.json)")
    elif wanted != actual:
        archive.unlink()  # a broken or changed download is not kept in the cache
        raise SystemExit(f"{name}: {archive.name} sha256 {actual} != expected {wanted}")
    return actual


def unpack(name: str, dep: dict, archive: Path, out: Path) -> list[str]:
    """Copy the wanted files to ``out/<name>/<into>`` (default ``bin``) and the licence files to
    ``out/<name>``."""
    target = out / name
    into = dep.get("into", "bin")
    if target.exists():
        shutil.rmtree(target)
    (target / into).mkdir(parents=True)
    need = {n.lower() for n in dep["need"]}
    with zipfile.ZipFile(archive) as zf:
        members = [m for m in zf.infolist() if not m.is_dir()]
        by_name = {PurePosixPath(m.filename).name.lower(): m for m in members}
        missing = sorted(need - by_name.keys())
        if missing:
            raise SystemExit(f"{name}: {archive.name} has no {', '.join(missing)}")
        folder = PurePosixPath(by_name[dep["need"][0].lower()].filename).parent
        if dep.get("copy", "need") == "folder":  # the program's folder, with its DLLs
            chosen = [m for m in members if PurePosixPath(m.filename).parent == folder]
        else:
            chosen = [by_name[n] for n in sorted(need)]
        # licence and readme files at the top of the archive (or of its single root folder)
        top_levels = {PurePosixPath(m.filename).parts[0] for m in members}
        root_depth = 1 if len(top_levels) == 1 and len(PurePosixPath(members[0].filename).parts) > 1 else 0
        docs = [m for m in members
                if len(PurePosixPath(m.filename).parts) == root_depth + 1
                and PurePosixPath(m.filename).name.lower().startswith(LICENSE_PREFIXES)]
        copied = []
        for member, dest_dir in [*((m, target / into) for m in chosen), *((m, target) for m in docs)]:
            dest = dest_dir / PurePosixPath(member.filename).name
            with zf.open(member) as src, dest.open("wb") as fh:
                shutil.copyfileobj(src, fh)
            copied.append(str(dest.relative_to(out)).replace(os.sep, "/"))
    return sorted(copied)


def fetch(names: list[str], out: Path, cache: Path, deps_file: Path = HERE / "deps.json") -> dict:
    deps = json.loads(deps_file.read_text(encoding="utf-8"))
    summary = {}
    for name in names:
        dep = deps[name]
        archive = download(dep["url"], cache / dep["url"].rsplit("/", 1)[-1])
        digest = verify(name, dep, archive, cache)
        files = unpack(name, dep, archive, out)
        (out / name / "SOURCE.txt").write_text(
            f"{name} {dep['version']}\nDownloaded from: {dep['url']}\nSHA-256: {digest}\n"
            f"Source code: {dep['source']}\nLicence: {dep['license']}\n", encoding="utf-8")
        summary[name] = {"version": dep["version"], "sha256": digest, "files": files}
        print(f"{name} {dep['version']}: {len(files)} files, sha256 {digest}")
    return summary


def install_hunspell(dictionaries: Path, package: Path) -> Path:
    """Copy the .dic/.aff files next to the Hunspell dictionaries that pyenchant ships (Windows),
    where its Enchant finds them. Returns that folder."""
    shipped = sorted(package.rglob("en_US.dic")) or sorted(package.rglob("*.dic"))
    if not shipped:
        raise SystemExit(f"no Hunspell dictionary folder inside {package}")
    folder = shipped[0].parent
    for path in sorted(dictionaries.glob("*.dic")) + sorted(dictionaries.glob("*.aff")):
        shutil.copy2(path, folder / path.name)
    return folder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("build/windows/deps"))
    parser.add_argument("--cache", type=Path, default=Path("build/windows/cache"))
    parser.add_argument("--hunspell-into", type=Path, metavar="PACKAGE",
                        help="also copy the Spanish dictionary into this pyenchant package folder")
    parser.add_argument("names", nargs="*", default=DEFAULT_NAMES)
    args = parser.parse_args(argv)
    fetch(args.names, args.out, args.cache)
    if args.hunspell_into:
        folder = install_hunspell(args.out / "spanish_dictionary" / "hunspell", args.hunspell_into)
        print(f"Spanish dictionary installed in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
