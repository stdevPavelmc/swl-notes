#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs inside the build container: builds the .deb from a clean copy of the source tree,
# checks it with lintian and copies the result to /src/dist.
set -eu

WORK=/tmp/build
rm -rf "$WORK"
mkdir -p "$WORK/swl-notes"
tar --exclude=./dist --exclude=./.git --exclude='*/__pycache__' -cf - . | tar -xf - -C "$WORK/swl-notes"

cd "$WORK/swl-notes"
# The version is written only in src/swl_notes/__init__.py: fill it in the man page and the
# metainfo, and give debian/changelog an entry for it if it has none (only in this copy of the
# tree; the repository is not touched). CI development builds pass
# DEB_VERSION=<version>~dev42+gabc1234 to give the package that version.
VERSION=$(python3 docker/stamp_version.py "${DEB_VERSION:-}")
if [ "$(dpkg-parsechangelog -S Version)" != "$VERSION" ]; then
    case "$VERSION" in
        *~dev*) message="Development build ${VERSION}." ;;
        *) message="New upstream release ${VERSION}; see /usr/share/doc/swl-notes/changelog.gz." ;;
    esac
    DEBFULLNAME="Pavel Milanes" DEBEMAIL="pavelmc@gmail.com" dch -b --newversion "$VERSION" \
        --distribution resolute --force-distribution "$message"
fi
echo "== swl-notes $VERSION"
dpkg-buildpackage --build=binary --no-sign

cd "$WORK"
echo "== desktop-file-validate"
desktop-file-validate swl-notes/data/swl-notes.desktop
echo "== lintian"
lintian --fail-on error,warning --display-info *.changes

mkdir -p /src/dist
cp -v ./*.deb /src/dist/
