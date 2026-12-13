# SPDX-License-Identifier: GPL-3.0-or-later
# SWL Notes — build, test and install.
#
#   make                build dist/swl-notes_<version>_all.deb inside Docker
#                       (DEB_VERSION=<version>~dev1 make: a development package with that version)
#                       The version is written only in src/swl_notes/__init__.py.
#   sudo make install   install that .deb with apt
#
# See README.md for the other targets.

IMAGE    := swl-notes-build:26.04
VERSION  := $(shell sed -n 's/^__version__ = "\([^"]*\)".*/\1/p' src/swl_notes/__init__.py)
DEB      := dist/swl-notes_$(VERSION)_all.deb
LRELEASE := /usr/lib/qt6/bin/lrelease
TS_FILES := $(wildcard translations/*.ts)
QM_FILES := $(patsubst translations/%.ts,src/swl_notes/i18n/%.qm,$(TS_FILES))

DOCKER_RUN = docker run --rm --user $$(id -u):$$(id -g) -e HOME=/tmp -e DEB_VERSION \
             -v "$(CURDIR)":/src -w /src $(IMAGE)

.PHONY: all deb image test qm i18n run install uninstall clean

all: deb

image:
	docker build -t $(IMAGE) -f docker/Dockerfile .

deb: image
	$(DOCKER_RUN) sh docker/build-deb.sh
	@echo
	@echo "Built $(if $(DEB_VERSION),dist/swl-notes_$(DEB_VERSION)_all.deb,$(DEB)) — install it with: sudo make install"

test: image
	$(DOCKER_RUN) sh -c 'make qm LRELEASE=$(LRELEASE) && python3 -m pytest -q -p no:cacheprovider'

# Compile translations into the Python package (inside Docker, so the host needs no Qt tools).
qm: $(QM_FILES)

src/swl_notes/i18n/%.qm: translations/%.ts
	@mkdir -p $(@D)
	@if [ -x "$(LRELEASE)" ]; then \
		$(LRELEASE) -silent $< -qm $@; \
	else \
		$(MAKE) image >/dev/null && $(DOCKER_RUN) $(LRELEASE) -silent $< -qm $@; \
	fi

# Refresh the .ts files with the strings currently marked with tr() in the code.
i18n: image
	$(DOCKER_RUN) sh -c 'pyside6-lupdate $$(find src -name "*.py" | sort) -no-obsolete -ts $(TS_FILES)'

run: qm
	@python3 -c 'import PySide6.QtWidgets' 2>/dev/null || { \
		echo "PySide6 is not installed on this machine. Install the runtime packages with:" >&2; \
		echo "  sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtmultimedia" >&2; \
		echo "(or run 'sudo make install' once: the .deb pulls in all dependencies)." >&2; \
		exit 1; }
	PYTHONPATH=src python3 -m swl_notes

install:
	@if [ ! -f "$(DEB)" ]; then \
		echo "$(DEB) not found: run 'make' (without sudo) first." >&2; exit 1; \
	fi
	apt-get install -y --reinstall "./$(DEB)"

uninstall:
	apt-get remove -y swl-notes

clean:
	rm -rf dist build src/*.egg-info src/swl_notes/i18n/*.qm .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
