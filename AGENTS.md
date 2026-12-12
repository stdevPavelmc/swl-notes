# Notes for coding agents (and humans)

SWL Notes is a Python 3 + PySide6 shortwave listening logbook, packaged as a Debian `.deb`.
[`IDEA.md`](IDEA.md) (in Spanish) is the **source of truth** for the design: read the relevant
section before changing behaviour, and update it (its version line and the decisions table) with
every change.

## Branches and releases

- `develop` is where all work happens: commit or merge there. Every push runs the tests and
  builds a development package (`.github/workflows/develop.yml`).
- `main` holds released versions only: merge `develop` into `main` when a version is ready. A push
  to `main` builds and tests the package on amd64 and arm64 and opens a **draft** GitHub release
  `v<version>` with the changelog section and the commits since the last release
  (`.github/workflows/release.yml`). A maintainer reviews and publishes it.
- Never push to `main` directly, and never publish a release, without the maintainer asking.

## Versions: `MAJOR.MINOR.PATCH`

[Semantic Versioning](https://semver.org): MAJOR when the data folder or the way of working
breaks, MINOR for new features, PATCH for fixes. The version lives in four places, and
`tests/test_version.py` checks that they agree:

1. `src/swl_notes/__init__.py` (`__version__`)
2. `debian/changelog` (a new entry on top)
3. `CHANGELOG.md` (the `## [x.y.z] - date` section, plus the compare link at the bottom)
4. `data/io.github.stdevPavelmc.swl-notes.metainfo.xml` (`<release>`) and the man page header
   `data/swl-notes.1`

## Changelog

[`CHANGELOG.md`](CHANGELOG.md) follows [Keep a Changelog](https://keepachangelog.com): every
user-visible change goes under `## [Unreleased]` (Added, Changed, Fixed, Removed, Database) in the
same commit. At release time that section becomes the new version.

## Authors and contributors

[`AUTHORS.md`](AUTHORS.md) credits everyone. Idea and initial realization: Pavel Milanes, CO7WT
<pavelmc@gmail.com>. Add a person under **Contributors** (one line: name, optional callsign and
email, GitHub user, what they did) when:

- the maintainer names someone as a contributor (in a message, an issue or a commit request), or
- a pull request from another GitHub user is merged: credit its author, and add a
  `Co-authored-by:` trailer for them when you squash or rewrite their commits.

Never remove or reorder existing entries. Do not add tools or AI agents as authors.

## Build and test

- `make` builds `dist/swl-notes_<version>_all.deb` in Docker (tests and lintian included);
  `sudo make install` installs it. `make test` runs the tests in Docker.
- Quick local run of the tests:
  `PYTHONPATH=src QT_QPA_PLATFORM=offscreen python3 -m pytest -q -p no:cacheprovider tests/`
- Translations: `make i18n`, translate every `type="unfinished"` entry in
  `translations/swl-notes_es.ts`, then `make src/swl_notes/i18n/swl-notes_es.qm`.

## Rules

- Tests never use the network, a real radio or a real sound device.
- CAT is receive only: never send PTT or any transmit command.
- Nothing is ever sent or posted by the program: email and social networks open drafts.
- Database migrations are idempotent, run in a transaction and bump the schema version.
- Every user-visible string goes through `tr()` and gets its Spanish translation.
