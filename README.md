# SWL Notes

Shortwave listening (SWL) logbook for Linux: log what you hear, with optional CAT control
through hamlib, FLAC recordings, images, and exports to CSV, ADIF and plain text.

> **Status:** early development (phase 0 — project skeleton). See [IDEA.md](IDEA.md) for the
> full design (in Spanish) and the phased plan.

## Build and install (Ubuntu 26.04)

Requirements: `make` and Docker, with your user in the `docker` group.

```bash
make                 # builds dist/swl-notes_<version>_all.deb inside Docker (tests + lintian)
sudo make install    # installs the .deb with apt
```

Other targets:

| Target | Description |
|---|---|
| `make test` | Run the test suite inside the build container |
| `make run` | Run the app from the source tree (needs `python3-pyside6.qtwidgets` on the host) |
| `make i18n` | Update `translations/*.ts` with new strings from the code |
| `make uninstall` | Remove the installed package (`sudo`) |
| `make clean` | Remove generated files |

To try the Spanish interface before the settings dialog exists: `SWL_NOTES_LANG=es make run`.

## Diagnostic tools

```
PYTHONPATH=src python3 -m swl_notes.tools.cat_probe --port 4532          # existing rigctld
PYTHONPATH=src python3 -m swl_notes.tools.cat_probe --model 1035 --serial /dev/ttyUSB0 --baud 38400   # FT-991A
PYTHONPATH=src python3 -m swl_notes.tools.audio_probe --list
PYTHONPATH=src python3 -m swl_notes.tools.audio_probe --device "USB" --seconds 15
```

The CAT client is receive-only: it has no PTT or other transmit commands.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
