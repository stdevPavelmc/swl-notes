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
# CI development builds: DEB_VERSION=1.1.0~dev42+gabc1234 gives the package that version (only in
# this copy of the tree; debian/changelog in the repository is not touched).
if [ -n "${DEB_VERSION:-}" ]; then
    DEBFULLNAME="Pavel Milanes" DEBEMAIL="pavelmc@gmail.com" dch -b --newversion "$DEB_VERSION" \
        --distribution resolute --force-distribution "Development build ${DEB_VERSION}."
fi
dpkg-buildpackage --build=binary --no-sign

cd "$WORK"
echo "== desktop-file-validate"
desktop-file-validate swl-notes/data/swl-notes.desktop
echo "== lintian"
lintian --fail-on error,warning --display-info *.changes

mkdir -p /src/dist
cp -v ./*.deb /src/dist/
