# SWL Notes for Windows — roadmap

Branch: `windows_support` (from `main` at 1.2.0). Goal: a Windows 10/11 x64 installer of SWL Notes
that bundles the latest stable **Hamlib** so the app starts and manages its own `rigctld` for CAT,
exactly as it does on Linux today, with no extra installs for the user.

Status (2026-12-13): **2.0.0 ready on `windows_support`**: M1–M5 done and green on GitHub
Actions (tests on Windows, build, install/update/uninstall/portable checks on Windows Server 2022
and 2025). Left: the manual tests below on a real Windows PC with a radio, then M6.

## Done so far

| Piece | Where |
|---|---|
| `system.py`: bundled `hamlib\bin` and `ffmpeg\bin` first on PATH, portable mode (`portable.txt`), no console windows (`CREATE_NO_WINDOW`, no stdin), restart of the frozen exe | `src/swl_notes/system.py` |
| Data folder `%LOCALAPPDATA%\swl-notes` on Windows (portable: `SWL Notes\data`) | `paths.py` |
| `swl-notes --self-test REPORT.json`: database, translations, FLAC, multimedia, hamlib models, rigctld with the dummy radio, ffmpeg, spelling, data folder | `selftest.py` |
| Fetch + verify hamlib 4.7.2 and ffmpeg 8.1 (SHA-256 pinned or upstream checksums) | `windows/deps.json`, `windows/fetch_deps.py` |
| PyInstaller one-folder build, .ico, version resource, portable .zip, Inno Setup installer | `windows/build.py`, `windows/swl-notes.iss` |
| CI: tests on Windows (non-blocking until M2), build, install/self-test/update/uninstall/portable on Windows Server 2022 and 2025 | `.github/workflows/windows.yml` |
| Release: the draft release gets the setup `.exe` and the portable `.zip` next to the `.deb` | `.github/workflows/release.yml` |
| Linux tests for all of it (no network) | `tests/test_system.py`, `tests/test_windows_build.py` |
| COM ports from the registry, `\\.\COM10`+ for hamlib | `cat/hamlib_models.py`, `cat/managed.py` |
| Locked files retried on Windows (replace, delete, folders) | `system.py`, attachments, FLAC, backup, bundle, EiBi, share |
| Email drafts with attachments through Simple MAPI (Outlook, Thunderbird…), `mailto:` fallback | `domain/mapi.py`, `domain/mail.py` |
| Spanish spelling dictionary (RLA-ES 2.9) bundled; the self-test requires Spanish and English | `windows/deps.json`, `selftest.py` |
| Windows test job is blocking | `.github/workflows/windows.yml` |

## 0. Where we start

The core is already portable: SQLite, the CAT client (plain TCP to rigctld or GQRX), recording
and playback with QtMultimedia, FLAC with soundfile, exports and backups (media paths are stored
with `/`, file names already avoid `\ / : * ? " < > |`, text I/O is UTF-8). The app **already
starts and supervises its own rigctld** (`cat/managed.py`, backend `MANAGED`, the default); on
Windows it only has to find the bundled `rigctld.exe` and a COM port.

What is Linux-only today (from a full survey of the code):

| Area | Where | What breaks on Windows |
|---|---|---|
| Data folder | `paths.py:16-18` | `~/.local/share` / `XDG_DATA_HOME` |
| Finding hamlib | `cat/managed.py:24`, `cat/hamlib_models.py:50`, `tools/cat_probe.py` | `which("rigctld")`/`which("rigctl")` on `PATH` only; empty model list if missing |
| Console windows | `managed.py:68`, `hamlib_models.py:55`, `export/share.py` | every `subprocess` call flashes a console from a windowed app |
| Serial ports | `cat/hamlib_models.py:61-73` | scans `/dev/ttyUSB*`, returns nothing; `COM10`+ needs `\\.\COM10` |
| Email with attachments | `domain/mail.py` | `xdg-email` missing → `mailto:` without attachments |
| Spell checking | `ui/spell.py` | pyenchant wheels have no Spanish dictionary; `locale.getlocale()` gives `Spanish_Spain` |
| App icon | `app.py:92-97` | icon theme + `data/` next to the source; empty when frozen |
| File locks | `os.replace`/`rmtree`/`unlink` in attachments, flac, share, backup, eibi | `PermissionError` while a file is open (player, Explorer, antivirus) |
| GQRX audio | `audio/pipewire.py`, `audio/recorder.py` | PipeWire only (already hides itself) |
| Self-restart | `main_window.py:1362-1368` | `sys.executable`/`orig_argv` differ in a frozen exe |
| Text encoding | `docker/stamp_version.py`, `tests/test_version.py` | `read_text()` without `encoding` = cp1252 |
| Tests | `tests/fake_ft991.py` (pty), symlinks, XDG trash | Unix-only helpers |
| Packaging/CI | `Makefile`, `docker/`, `debian/`, workflows | Debian/Docker/Ubuntu only |

## 1. Technical decisions (proposed)

| Topic | Choice | Why |
|---|---|---|
| Version | **2.0.0** for the first Windows release | AGENTS.md: a new platform is a MAJOR bump |
| Python / Qt | Python 3.12 (as Linux), PySide6 wheels from PyPI, pinned in `windows/requirements.txt` | wheels include QtMultimedia with the FFmpeg backend (plays FLAC), Qt translations, `pyside6-lrelease` |
| Freezing | **PyInstaller, one-folder** build | most used with PySide6, fast CI builds, easy to debug; Nuitka/`pyside6-deploy` can be tried later for size |
| Installer | **Inno Setup 6**, per-user install (no admin) in `%LOCALAPPDATA%\Programs\SWL Notes` (all users optional), plus a portable `.zip` | no UAC prompt; supported by winget; simple scripted builds |
| Updates | a fixed Inno `AppId`: a newer setup run over an installed SWL Notes updates it in place (same folder, closes the running app, replaces the program files completely, keeps the data folder); silent: `setup.exe /SILENT /CLOSEAPPLICATIONS`. Portable: unzip the new version over the old folder (the `data` folder is not in the .zip) | the release workflow tests both on clean Windows runners |
| Hamlib | **4.7.2** (latest stable, 2026-06-21, includes rigctld security fixes), official `hamlib-w64-4.7.2.zip` from the Hamlib GitHub release; version + SHA-256 pinned in `windows/hamlib.lock`, downloaded and verified in CI, unpacked to `<app>\hamlib\bin` | no pip package exists; pinning makes builds reproducible; bumping it is a one-line PATCH commit |
| Hamlib licence | LGPL-2.1: ship its `COPYING.LIB`, README and a link to the exact source tarball; we only run its executables | compliance |
| Data folder | `%LOCALAPPDATA%\swl-notes` (non-roaming: recordings are large), `--data-dir`/`SWL_NOTES_DIR` unchanged | same portable folder layout as Linux, so a backup moves between both |
| Serial ports | stdlib `winreg` (`HARDWARE\DEVICEMAP\SERIALCOMM`), friendly names optional | no new dependency |
| ffmpeg | **bundled**: `ffmpeg.exe` + `ffprobe.exe` from the BtbN GPL build of the 8.1 release branch (`windows/deps.json`), checked against its `checksums.sha256` | FFmpeg itself publishes only source code; ffmpeg.org's download page points Windows users to the gyan.dev and BtbN builds. BtbN's are built automatically on GitHub from the official source and published with checksums, so they can be fetched and verified in CI. GPL build: fine for a GPL-3.0 app; its licence and source link ship in `ffmpeg\` |
| Email | Simple MAPI (`MAPISendMailW` via `ctypes`): works with Outlook and Thunderbird; fallback `mailto:` + open the folder | attachments like `xdg-email` |
| GQRX audio | hidden on Windows in 2.0; WASAPI loopback is a later milestone | QtMultimedia has no loopback capture |
| Signing | ship unsigned first (SmartScreen warning documented); apply to **SignPath Foundation** (free for OSS; needs automated builds and MFA) | avoids antivirus false positives and SmartScreen later |
| Windows on ARM | not in 2.0 (Hamlib ships x64 only; x64 emulation works) | later |

## 2. Milestones

Each milestone ends green in CI. Portability fixes (M1) also help Linux, so they can land on
`develop` as normal PATCH/MINOR commits and be merged into `windows_support`; the commit that adds
the Windows build and installer (M4) bumps to **2.0.0**.

### M1 — Portable core (size: M)
1. **(done)** `paths.default_data_dir()`: `%LOCALAPPDATA%\swl-notes` on Windows (keep XDG on Linux).
2. **(done: bundled tools go first on PATH)** `cat/hamlib_tools.py`: one `find_hamlib(tool)` used by managed, models and cat_probe — order:
   the path in Settings → bundled `<app>/hamlib/bin` → `PATH`. Show the hamlib version in About.
3. **(done)** A `run_hidden()` helper: `creationflags=CREATE_NO_WINDOW` on Windows, `encoding="utf-8",
   errors="replace"` instead of `text=True`; use it for every `subprocess` call.
4. **(done)** `serial_ports()`: COM ports from the registry on Windows; prefix `\\.\` for `COM10`+ when
   building the `-r` argument.
5. **(done: `system.replace/rmtree/unlink`, ~1.5 s of retries)** File-lock tolerant helpers: a few retries, then a clear
   message; stop the player before replacing a recording.
6. App icon from package data (`swl_notes/resources/swl-notes.svg` + `.ico`), not from `data/`.
7. **(done)** Self-restart that works when frozen (`sys.frozen` → `sys.executable` + `sys.argv[1:]`).
8. `encoding="utf-8"` in `stamp_version.py` and the tests.
9. **(done)** Wording: "Linux SDR"/"install libhamlib-utils"/`/dev/ttyUSB0` hints become per-platform.

### M2 — Windows CI for tests (size: M) — done: the Windows test job passes and is blocking
1. `windows/requirements.txt` (pinned: PySide6, numpy, soundfile, pyenchant, pytest, pyinstaller).
2. Job `windows-test` (windows-latest) in `develop.yml`: ruff, `pyside6-lrelease`, download +
   verify Hamlib, put `hamlib\bin` on `PATH`, run pytest offscreen.
3. Make the suite cross-platform: skip `fake_ft991` (pty) on Windows and add a TCP-based
   managed-rigctld test with hamlib's dummy rig (`-m 1`); no symlinks in tests; trash test per
   platform; mocked xdg tests become "mail launcher" tests per platform.

### M3 — Windows features (size: M)
1. **(done, `domain/mapi.py`; to try by hand with Thunderbird and Outlook)** Email via Simple MAPI with attachments; test with Thunderbird and Outlook.
2. **(done: RLA-ES `es_ES` 2.9 next to pyenchant's English dictionaries; Qt's locale name)** Spell checking: ship `es_ES` and `en_US` Hunspell dictionaries (LibreOffice dictionaries,
   licences in `windows/licenses/`) and point enchant at them; map Windows locale names.
3. ffmpeg: bundled (done); nothing to configure.
4. GQRX remote control (TCP 7356) works as is; the "GQRX output" audio source stays hidden.

### M4 — Freeze and installer (size: M) → **2.0.0**
1. `windows/swl-notes.spec` (PyInstaller, one-folder, windowed, icon, version resource from
   `__version__`, `.qm` + resources + Qt plugins: multimedia, imageformats incl. SVG).
2. Copy Hamlib `bin\` (exe + DLLs) and its licence into `hamlib\`.
3. `windows/swl-notes.iss` (Inno Setup): per-user install, Start-menu shortcut, optional desktop
   icon, uninstaller **keeps the data folder**, upgrade in place, English and Spanish setup
   languages, licence page (GPL-3.0).
4. `--self-test` command-line option (exit code, log file) used by CI: opens a temporary data
   folder, loads the Spanish `.qm`, lists hamlib models (> 0), starts the bundled rigctld with the
   dummy rig, reads the frequency over CAT, records and plays 1 s of silence to FLAC, exits.
5. Version stamping: `stamp_version.py` also writes the Windows version resource and the Inno
   `AppVersion`, keeping `__init__.py` as the single source.

### M5 — Release pipeline (size: S) — done, to be proven on GitHub
1. `windows.yml` (called by `develop.yml` on every push to `develop` and pull request, by
   `release.yml` on `main`, or run by hand): tests on Windows, build, then on clean Windows Server 2022 and 2025 runners:
   silent install → `--self-test` → update in place over it (a stale program file must vanish,
   the data folder must stay) → `--self-test` → uninstall (data folder stays) → portable `.zip`
   `--self-test` (must use `SWL Notes\data`).
2. `release.yml`: the draft release gets `swl-notes-<version>-windows-x64-setup.exe` and
   `…-portable.zip` in `SHA256SUMS`, with "Install on Windows" notes (SmartScreen while unsigned).
3. Development builds are artifacts named `<version>-dev<run>+g<commit>`.
4. Later (M6): an in-app "Check for updates" (Help menu) that compares the version with the
   latest GitHub release and offers to download and run the new setup (`/SILENT
   /CLOSEAPPLICATIONS`); off by default, since the app sends nothing on its own.

### M6 — Hardening and distribution (size: S–M, after 2.0.0)
1. SignPath Foundation application, `CODE_SIGNING_POLICY.md`, signing step in `release.yml`.
2. winget manifest (`stdevPavelmc.SWLNotes`) submitted to `microsoft/winget-pkgs` per release.
3. A Renovate/Dependabot-style check for new Hamlib releases (PATCH bump when updated).
4. Later: WASAPI loopback capture for GQRX/SDR audio; Windows on ARM; Nuitka build size test.

## 3. Test plan

**Automated (every push, M2+):**
- Full pytest suite on `windows-latest` and Linux; Linux `.deb` build unchanged.
- Managed rigctld with the bundled Hamlib dummy rig (start, connect, set/read frequency and mode,
  stop, restart after a crash).
- `rigctl -l` parsing against the real Windows output (fixture captured from 4.7.2).
- Frozen-app smoke test: silent install (`/VERYSILENT /CURRENTUSER`) on the runner, then
  `swl-notes.exe --self-test`, then silent uninstall and a check that the data folder is kept.
- A backup made on Linux, unzipped on Windows, opens with its media (and the other way round).

**Manual (before each Windows release, Windows 10 22H2 and Windows 11, clean VM + real PC):**
- Install without admin, Start menu, first-run wizard, English/Spanish UI.
- CAT with a real radio over USB (FT-991A: Silicon Labs CP210x driver, `COMn`), PL-880 audio via
  a microphone input, a radio on `COM10`+, unplug/replug the cable while logging.
- External rigctld and GQRX for Windows (TCP 7356) still work.
- Recording, FLAC playback, attachments, images, exports (ADIF, CSV, …), backup/restore.
- Reception report email with attachments in Thunderbird and Outlook; mailto fallback.
- Share card + video with ffmpeg installed and without it.
- Spelling in Spanish and English; dark/light theme; 125–150 % display scaling.
- Upgrade over the previous version; uninstall keeps `%LOCALAPPDATA%\swl-notes`.
- SmartScreen/Defender behaviour of the unsigned (later signed) installer.

## 4. Release checklist (2.0.0)

1. M1–M5 merged into `windows_support`, CI green on Linux and Windows.
2. `__version__ = "2.0.0"`, CHANGELOG `## [2.0.0]` (Added: Windows installer with Hamlib 4.7.2…).
3. IDEA.md (new §: Windows), AGENTS.md (Windows build), README (Install on Windows), wiki
   (Installation → Windows, Radios-and-CAT → COM ports and drivers, FAQ → SmartScreen).
4. Merge `windows_support` → `develop` → `main`, tag `v2.0.0`; the draft release has the `.deb`,
   the Windows setup `.exe`, the portable `.zip` and `SHA256SUMS`; review and publish by hand.
5. Afterwards: winget submission, SignPath once accepted.

## 5. Risks

| Risk | Mitigation |
|---|---|
| Antivirus false positives on PyInstaller builds | signing (M6), one-folder build (fewer flags than one-file), report to Microsoft |
| Hamlib Windows zip layout changes | `fetch_deps.py` checks for `rigctld.exe` and `rigctl.exe` and fails clearly |
| BtbN's `latest` ffmpeg build is replaced (the 8.1 branch gets fixes) | verified against BtbN's checksums each time; pin the SHA-256 in `deps.json` for fully reproducible releases (and update it as a PATCH) |
| Installer size (PySide6 + ffmpeg + hamlib) | the build job prints the sizes; drop unused Qt modules in PyInstaller if needed |
| USB-serial driver problems | wiki page per common radio interface; the "Test CAT" button shows rigctld's error |
| Files locked by other programs | retry helpers (M1), stop playback before file operations |
| No Windows tester on hand | CI smoke test + a Windows VM; ask for testers in the release notes |

## Sources

- Hamlib releases (4.7.2, `hamlib-w64-4.7.2.zip`): <https://github.com/Hamlib/Hamlib/releases>
- Hamlib download page: <https://github.com/Hamlib/Hamlib/wiki/Download>
- Hamlib Windows README (DLLs must be next to / on PATH): <https://hamlib.sourceforge.net/manuals/4.7/Rdmewin.html>
- pyside6-deploy (Nuitka based): <https://doc.qt.io/qtforpython-6/deployment/deployment-pyside6-deploy.html>
- PyInstaller: <https://pypi.org/project/pyinstaller/>
- Inno Setup GitHub Action: <https://github.com/Minionguyjpro/Inno-Setup-Action>
- winget manifest submission: <https://learn.microsoft.com/windows/package-manager/package/repository>
- SignPath Foundation (free OSS signing): <https://signpath.org/> and <https://signpath.org/terms>
- Gqrx Windows binary: <https://www.rtl-sdr.com/windows-binary-of-gqrx-released/>
- FFmpeg Windows builds by BtbN (latest, checksums): <https://github.com/BtbN/FFmpeg-Builds/releases/tag/latest>
