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
dpkg-buildpackage --build=binary --no-sign

cd "$WORK"
echo "== desktop-file-validate"
desktop-file-validate swl-notes/data/swl-notes.desktop
echo "== lintian"
lintian --fail-on error,warning --display-info *.changes

mkdir -p /src/dist
cp -v ./*.deb /src/dist/
