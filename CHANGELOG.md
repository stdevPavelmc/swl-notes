# Changelog

All notable changes to SWL Notes are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html): **MAJOR** for changes that
break the data folder or the way the program is used, **MINOR** for new features, **PATCH** for
fixes.

## [Unreleased]

## [2.1.2] - 2026-12-28

### Fixed

- Build: the version stamping script reads and writes UTF-8 on every system (it failed on Windows
  with the new translations of the metainfo).

## [2.1.1] - 2026-12-28

### Added

- Interface, Human Text export and application menu entry in eleven more languages: **Arabic, Bengali,
  Chinese (Simplified), French, German, Hindi, Indonesian, Italian, Portuguese, Russian and
  Urdu**. Choose one in ⚙ → Listener → *Interface language*; the first run uses the system's
  language, or English if it has no translation. Arabic and Urdu are laid out from right to left.
- Spell checking also uses the dictionary of the interface language if it is installed. Without
  one, comments in that language are not marked as misspelled.
- Human Text export: the first line of each session ends with the city and country of its
  location: "RX session for December 29, 2026 from 0146 UTC, from Camagüey, Cuba".
- SINPO boxes: Backspace in an empty box goes back to the box on its left, with its digit selected.

### Changed

- Human Text export in Spanish: the first line says "a partir de las 0146 UTC" instead of
  "desde las 0146 UTC".
- SINPO boxes: entering a box that has a digit selects it, so typing a new one replaces it.
- Documentation: the Windows version is proven in real use and works the same as the Linux one.

## [2.0.0] - 2026-12-13

### Added

- **Windows 10/11 (x64)**: an installer and a portable `.zip`, built and tested on GitHub Actions.
  - The installer needs no administrator rights (`%LOCALAPPDATA%\Programs\SWL Notes`); running a
    newer one over an installed SWL Notes updates it in place and keeps the data.
  - The portable `.zip` keeps its data folder next to the program (`SWL Notes\data`); unzip a new
    version over it to update.
  - Includes **Hamlib 4.7.2** (SWL Notes starts its own `rigctld`, as on Linux), **ffmpeg 8.1**
    for the shared video, and the Spanish and English spelling dictionaries.
  - Serial ports are listed as COM ports (COM10 and above work too).
  - Reception reports open in the Windows mail program (Outlook, Thunderbird…) with the
    attachments (Simple MAPI).
- `swl-notes --self-test REPORT.json`: checks the database, translations, FLAC, audio, Hamlib
  (with its dummy radio), ffmpeg, spelling and the data folder, and writes a report.

### Changed

- Default data folder on Windows: `%LOCALAPPDATA%\swl-notes` (Linux: unchanged,
  `~/.local/share/swl-notes`). Its contents are the same on both systems: a backup made on one
  can be unzipped on the other.
- The GQRX option reads "SDR receiver" (GQRX runs on Windows too).

## [1.2.0] - 2026-12-12

### Added

- Settings → Listener → **Physical QSL Address** (4 lines): the email reception reports add it
  after the QSL request, as the postal address for a paper QSL card.
- About (F1) links to the user guide on the project wiki.

### Changed

- The version is written only in `src/swl_notes/__init__.py`; the build fills it in the man page,
  the AppStream metainfo and `debian/changelog`.
- Versioning rule: every commit bumps the version (PATCH for fixes and tweaks, MINOR for features,
  MAJOR for breaking changes); the draft release lists every version since the previous release.

### Database

- Schema v10: `operator.qsl_address`.

## [1.1.0] - 2026-12-12

### Added

- GQRX as a CAT connection (its rigctld-like protocol on port 7356): frequency, mode and an
  S-meter calibrated with an "S9 = … dBFS" level; recording of GQRX's own audio through
  PipeWire (`pw-record`).
- Station Book (📖, Ctrl+Shift+B): contact person, emails, postal address, notes and aliases
  of each station; merge a station into another as an alias; add the names from the log.
- Email Report to Station / Email Report: an English reception report with the listening's
  details and attachments, opened as a draft in the mail program through `xdg-email`.
- Share on X, Facebook, Reddit, Bluesky and Mastodon: the post opens with the text, an info
  card is on the clipboard, and a folder holds the card, the images, the other files and an
  MP4 slideshow of the card and the images over the recording (`ffmpeg`).
- "Search for it": a Google search, through `xdg-open`, for the frequency, language, band,
  mode, day or night at the location and its city and country.
- Band dial: the active session's stations in green, older sessions' from the last 7 days
  (around this hour, once each) in cyan.
- AUTHORS.md, this changelog, and the author in the About box, the man page and the README.
- GitHub Actions: tests and a development package on `develop`, amd64 + arm64 checked
  packages and a draft release on `main`.

### Changed


- Needle S-meter on the LED panel instead of the bar meter.
- Listening form: Record and Search for it after the SINPO, Image at the top of the
  attachments' side column, comments and attachments of equal height.
- "Band dial history" defaults to 7 days (it was 30).
- `make install` reinstalls the same version.

### Database

- Schema v8: `radio.cat_protocol` and `radio.s9_dbfs` (GQRX).
- Schema v9: `station_book` and `station_alias`. Both migrations run by themselves at start.

## [1.0.0] - 2026-12-10

### Added

- First release: sessions and listenings log, live CAT through hamlib (receive only), LED
  frequency display and S-meter, FLAC recordings, images and any file as attachments.
- Export to CSV, ADIF and Human Text; one-click .zip backup.
- EiBi broadcast schedules offered in the Station drop-down.
- Band dial above the LED with logged and EiBi stations; band list by ITU region.
- Listened time, readable recording names, session merge.
- English and Spanish interface, icon, man page, AppStream metainfo, About (F1).

## [0.1.0] - 2026-12-10

### Added

- Project skeleton, empty main window, Spanish translation pipeline and Debian packaging
  built in Docker.

[Unreleased]: https://github.com/stdevPavelmc/swl-notes/compare/v2.1.2...develop
[2.1.2]: https://github.com/stdevPavelmc/swl-notes/compare/v2.0.0...v2.1.2
[2.0.0]: https://github.com/stdevPavelmc/swl-notes/compare/v1.2.0...v2.0.0
[1.2.0]: https://github.com/stdevPavelmc/swl-notes/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/stdevPavelmc/swl-notes/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/stdevPavelmc/swl-notes/compare/v0.1.0...v1.0.0
[0.1.0]: https://github.com/stdevPavelmc/swl-notes/releases/tag/v0.1.0
