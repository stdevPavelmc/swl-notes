# SWL Notes

Shortwave listening (SWL) logbook for Linux and Windows. Log what you hear, when (always UTC) and how:
station, mode, language, S-meter and SINPO, with comments, FLAC recordings, screenshots and any
other file. Interface in 13 languages: English, Spanish, Arabic, Bengali, Chinese (Simplified),
French, German, Hindi, Indonesian, Italian, Portuguese, Russian and Urdu.

## Features

- **Always ready to log.** The panel starts on *New listening*; a session is created when you save.
  A short first-run wizard asks for your name, location and radio.
- **Sessions tree** by year → month → session → band, with search by station or kHz. A session
  split by an interruption (up to 1 h, same location) can be merged back with its neighbour.
- **Frequency display** you can drive from the keyboard, mouse clicks or the wheel, with the band
  shown next to it, and suggestions from your own log within ±5 kHz. Click the band (or Ctrl+B)
  for a list of broadcast, CB, FM and HF amateur bands of your ITU region: one click tunes to the
  start of the band in AM, LSB or USB.
- **EiBi schedules.** The season's list (A/B) is downloaded from
  [eibispace.de](http://www.eibispace.de/) in the background; when you enter *Station*, the
  stations on the air at that frequency and UTC time are offered in the drop-down.
- **CAT through hamlib** (`rigctld`): frequency, mode and live S-meter, using a `rigctld` you
  already run or one SWL Notes starts for you (⚙ → Radios). Receive only: SWL Notes never sends
  PTT or any transmit command.
- **Station Book** (📖): stations' emails, contact person, postal address, notes and aliases
  (short forms and typos, merged with right click → *Merge / Alias*). **✉ Email Report to Station**
  opens a reception report in English in your mail program, with the recording and images attached.
- **Share** on X, Facebook, Reddit, Bluesky or Mastodon: the post opens with the text, an info card
  is on the clipboard and a folder holds the card, the images and a video of the recording
  (ffmpeg) showing the card and each image in turn.
- **GQRX** (Linux SDR) through its own remote control (Tools → Remote control, port 7356): GQRX is
  not hamlib, so SWL Notes speaks its protocol, with an "S9 = … dBFS" calibration for the S-meter.
- **Recordings** in FLAC from any audio input, or only GQRX's output through PipeWire (optional normalization to −1 dBFS), plus images and
  other files by drag and drop or Ctrl+V.
- **Export** to CSV, ADIF (`.adi`/`.adx`) and a readable text log, by year, month, session, band
  or date range, optionally as a ZIP with the attachments.
- **Portable data folder** and one-click backup.

## Install (Ubuntu 26.04)

Download `swl-notes_<version>_all.deb` from the
[releases](https://github.com/stdevPavelmc/swl-notes/releases), then:

```bash
sudo apt install ./swl-notes_*_all.deb
```

One package for amd64 and arm64. hamlib's `rigctld` comes with it, as a dependency. The user guide
is in the [wiki](https://github.com/stdevPavelmc/swl-notes/wiki).

## Install (Windows 10/11, x64)

Proven in real use: it works the same as the Linux version (only recording GQRX's own output, which
needs PipeWire, is Linux only).

From the same [releases](https://github.com/stdevPavelmc/swl-notes/releases) page:

- **`swl-notes-<version>-windows-x64-setup.exe`**: installs SWL Notes for your user, without
  administrator rights. To update, run the setup of a newer version: it replaces the program and
  keeps your data.
- **`swl-notes-<version>-windows-x64-portable.zip`**: unzip it anywhere (a USB stick too) and run
  `SWL Notes\swl-notes.exe`; the data folder is `SWL Notes\data`. To update, unzip a newer version
  over it.

Both include Hamlib (SWL Notes starts its own `rigctld`), ffmpeg and the Spanish and English
spelling dictionaries. The files are not signed yet, so Windows SmartScreen may warn the first
time: *More info → Run anyway*. Radios appear as COM ports; USB cables need their driver (for
example Silicon Labs CP210x for Yaesu and Icom radios).

## Data

Everything lives in one folder, `~/.local/share/swl-notes/` on Linux (or `$XDG_DATA_HOME/swl-notes`),
`%LOCALAPPDATA%\swl-notes` on Windows (`SWL Notes\data` for the portable copy):
the SQLite database (settings included), `multimedia/` with recordings, images and files, and
`eibi/` with the downloaded schedules. Paths inside are relative, so the folder can be copied to
another computer, also between Linux and Windows. Use another folder with
`swl-notes --data-dir /path` or `SWL_NOTES_DIR`.

Make backups with ⚙ → General → *Back up to .zip…* rather than copying the folder while the app
is open.

## Keyboard

| Shortcut | Action |
|---|---|
| Ctrl+Enter | Save |
| Esc | Cancel editing / discard |
| Ctrl+E, F2 | Edit the loaded listening |
| Ctrl+N | Start a new session |
| Ctrl+R | Record / stop |
| Ctrl+P | Play / stop |
| Ctrl+I | Add image |
| Ctrl+B | Band list |
| Ctrl+Shift+B | Station Book |
| Ctrl+Shift+↑ / ↓ | Merge the selected session with the previous / next one |
| Ctrl+F | Search the tree |
| Ctrl+Shift+E | Export… |
| Ctrl+, | Settings |

## Build from source

Requirements: `make` and Docker, with your user in the `docker` group.

```bash
make                 # builds dist/swl-notes_<version>_all.deb inside Docker (tests + lintian)
sudo make install    # installs the .deb with apt
```

| Target | Description |
|---|---|
| `make test` | Run the test suite inside the build container |
| `make run` | Run the app from the source tree (needs `python3-pyside6.qtwidgets` on the host) |
| `make i18n` | Update `translations/*.ts` with new strings from the code |
| `make uninstall` | Remove the installed package (`sudo`) |
| `make clean` | Remove generated files |

`SWL_NOTES_LANG=es make run` forces the Spanish interface whatever the setting says.
`swl-notes --self-test report.json` checks an installation (database, translations, audio, Hamlib
with its dummy radio, ffmpeg, spelling) and writes a JSON report.

The Windows installer and portable `.zip` are built on Windows by `windows/build.py`
(PyInstaller + Inno Setup, Hamlib and ffmpeg from `windows/deps.json`); GitHub Actions does it in
`.github/workflows/windows.yml`. See [docs/windows-roadmap.md](docs/windows-roadmap.md). The full
design (in Spanish) is in [IDEA.md](IDEA.md).

### Diagnostic tools

```
PYTHONPATH=src python3 -m swl_notes.tools.cat_probe --port 4532          # existing rigctld
PYTHONPATH=src python3 -m swl_notes.tools.cat_probe --model 1035 --serial /dev/ttyUSB0 --baud 38400   # FT-991A (Windows: --serial COM3)
PYTHONPATH=src python3 -m swl_notes.tools.audio_probe --list
PYTHONPATH=src python3 -m swl_notes.tools.audio_probe --device "USB" --seconds 15
```

## Development

All work happens on the `develop` branch; `main` only receives finished versions. Pull requests go
to `develop`. Versions follow [Semantic Versioning](https://semver.org) and every change is noted
in [CHANGELOG.md](CHANGELOG.md) under *Unreleased*; [AGENTS.md](AGENTS.md) has the details.

- **develop** (GitHub Actions, every push and pull request): lint and tests on Linux and Windows,
  then three build artifacts: the development package `swl-notes_<version>~dev<n>+g<commit>_all.deb`
  and the Windows installer and portable `.zip` (installed, updated, uninstalled and run with
  `--self-test` on clean Windows first).
- **main**: the package is built and tested on amd64 and arm64, the Windows files are built and
  checked, and a draft release `v<version>` is prepared with the `.deb`, the Windows setup and
  `.zip`, their checksums and the changes since the previous version.

## Authors

Idea and initial realization: **Pavel Milanes, CO7WT** <pavelmc@gmail.com>. Everyone who has
contributed is listed in [AUTHORS.md](AUTHORS.md). Changes per version: [CHANGELOG.md](CHANGELOG.md).

## Credits

Broadcast schedules: [EiBi](http://www.eibispace.de/) by Eike Bierwirth. CAT:
[Hamlib](https://hamlib.github.io/).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
