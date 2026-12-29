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

## Versions: `MAJOR.MINOR.PATCH`, bumped in every commit

[Semantic Versioning](https://semver.org). Every commit that changes the program or its build
bumps the version **in that same commit**:

| Change | Bump | Example |
|---|---|---|
| A fix, a CI or build tweak, or a tweak to a feature already committed | PATCH | 1.0.0 → 1.0.1 |
| A new feature (in the commit that adds it) | MINOR, PATCH back to 0 | 1.0.0 → 1.1.0 |
| A breaking change: a new platform (Windows, macOS, Android…), or a data folder or way of working that no longer works as before | MAJOR, the rest back to 0 | 1.6.67 → 2.0.0 |

One bump per commit: when a commit mixes changes, the biggest one decides. Commits that only touch
documents outside the package (IDEA.md, AGENTS.md, the wiki) do not bump.

The version is written in **one place only**: `__version__` in `src/swl_notes/__init__.py`.
Everything else reads it:

- the code (`--version`, About, exports) and `pyproject.toml` (`version = { attr = … }`);
- the `Makefile` (the `.deb` name) and both GitHub workflows;
- the package build: `docker/stamp_version.py` fills `@VERSION@`/`@DATE@` in the man page
  `data/swl-notes.1`, adds a `<release>` to the metainfo if it has none, and `build-deb.sh` adds
  a `debian/changelog` entry for the version when the top one differs (only in the build copy).

So a bump is two edits in the same commit: `__version__`, and a new
`## [x.y.z] - YYYY-MM-DD` section in `CHANGELOG.md` (see below). `tests/test_version.py` checks
that they agree. The README and the wiki never name a version.

Merging `develop` into `main` publishes the newest version: the draft release `v<version>`
collects the CHANGELOG sections of every version since the previous release.

## Changelog

[`CHANGELOG.md`](CHANGELOG.md) follows [Keep a Changelog](https://keepachangelog.com). Each bumping
commit adds its section on top, right below the (normally empty) `## [Unreleased]` heading:
`## [x.y.z] - YYYY-MM-DD` with Added, Changed, Fixed, Removed or Database. Its date is used by the
man page and the metainfo. When a version is released on `main`, add its compare link at the
bottom (`[x.y.z]: …/compare/v<previous>...vx.y.z`) and move the `[Unreleased]` link to it.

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
- Windows: `windows/build.py` (on Windows) makes the installer and the portable `.zip`;
  `windows/deps.json` pins Hamlib, ffmpeg and the Spanish dictionary (bumping one is a PATCH).
  `.github/workflows/windows.yml` tests, builds, installs and runs `--self-test` on clean Windows;
  it must stay green. Platform-specific code goes through `src/swl_notes/system.py`.
- Translations: `make i18n`, translate every `type="unfinished"` entry in **all** the
  `translations/*.ts`, then `make qm`. The Human Text export has its own texts in
  `src/swl_notes/export/human_texts.py`; `tests/test_translations.py` checks that all is complete.

## Rules

- Tests never use the network, a real radio or a real sound device.
- CAT is receive only: never send PTT or any transmit command.
- Nothing is ever sent or posted by the program: email and social networks open drafts.
- Database migrations are idempotent, run in a transaction and bump the schema version.
- Every user-visible string goes through `tr()` and gets its translation in every language of
  `translations/`.
