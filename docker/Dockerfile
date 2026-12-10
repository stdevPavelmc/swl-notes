# SPDX-License-Identifier: GPL-3.0-or-later
# Clean build environment for SWL Notes: Ubuntu 26.04 + Debian packaging tools.
# Build dependencies are read from debian/control, so that file is the single source of truth.
FROM ubuntu:26.04

ENV DEBIAN_FRONTEND=noninteractive \
    LANG=C.UTF-8 \
    QT_QPA_PLATFORM=offscreen

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential devscripts equivs lintian desktop-file-utils pyside6-tools \
 && rm -rf /var/lib/apt/lists/*

COPY debian/control /tmp/control
RUN apt-get update \
 && mk-build-deps --install --remove \
      --tool "apt-get -y --no-install-recommends" /tmp/control \
 && rm -rf /var/lib/apt/lists/* /tmp/control /*.buildinfo /*.changes

WORKDIR /src
