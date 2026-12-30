# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

CleanX is an interactive terminal tool (Python 3.10+, Ubuntu/Debian) that scans for and reclaims disk space. Runtime code uses the standard library only; pytest and ruff are the only dev dependencies.

## Commands

```bash
pip install -r requirements-dev.txt   # pytest + ruff
python3 main.py                       # run the app (interactive; prompts for sudo)
python3 -m pytest -v                  # all tests
python3 -m pytest tests/test_fs_utils_delete_path_content.py::test_delete_symlink   # single test
ruff check .                          # lint
```

CI (`.github/workflows/tests.yml`) runs pytest and then `ruff check .` on pushes and PRs to `main`. Ruff is unpinned (`>=0.6`) and `ruff.toml` only sets `ignore`, so the active rules depend on the installed version's defaults.

The app really deletes files and runs `apt-get`/`snap`/`swapoff`. Dry Run is off at startup and can only be enabled from the menu (`9`); there is no CLI flag.

## Architecture

`main.py` is the menu loop. Each menu item calls one entry function in `modules/` (`manage_*`, `clean_*`, `remove_*`), which owns its whole screen: header, scan, report, confirm, execute, `wait_for_enter()`. Modules build on `core/` (state, sudo, filesystem) and `ui/` (colors, prompts, centered printing).

To add a feature, create the module, then update `main.py` in three places: the printed menu, the `valid` choices, and the dispatch chain. If it needs sudo, also add it to the sudo-gated tuple; modules additionally check `state.HAS_SUDO_PERM` themselves.

### Rules that span files

- **Shared state:** use `from core import state` and read `state.IS_DRY_RUN` / `state.HAS_SUDO_PERM`. `from core.state import IS_DRY_RUN` copies the value and goes stale.
- **Deletions go through `delete_path_content()`** in `core/fs_utils.py`. It enforces the protected-path guard, Dry Run, and sudo. The README promises this holds for every deletion, so don't call `unlink`/`rmtree`/`rm` from modules.
  - For a directory it deletes only the children unless `delete_root=True`.
  - The protection check runs before the Dry Run check, so Dry Run reports `[BLOCKED]` accurately. Keep that order.
  - Symlinks skip the protection check because only the link is removed. Broken symlinks need `is_symlink()`, since `exists()` is False for them.
  - The home directory is protected by exact match only. Don't add `/root` or the home directory to `_PROTECTED_PREFIXES`; that would block cleaning `~/.cache`.
- **Mutating commands go through `_run(cmd, use_sudo)`**, which handles Dry Run and returns a bool. It discards output. Package managers (`apt-get`, `apt`, `dpkg`, `snap`, `flatpak`) run without a time limit; everything else gets 60 seconds unless the caller passes `timeout=` (seconds, or `None` for no limit). Read-only queries call `subprocess` directly, and so still run in Dry Run.
- **Parsing apt/dpkg output:** pass `env=_apt_env()` to force the C locale; otherwise matching English text silently fails on localized systems.
- **Home directory:** use `get_user_home()`, not `Path.home()`, so `sudo python3 main.py` targets the invoking user (`SUDO_USER`).
- **Circular import:** `core/sudo.py` imports `app_logo` from `main` inside `attempt_elevation()`. Keep it local.

### Program removal (`modules/program_removal.py`)

This is the most complex module. It searches APT/Snap/Flatpak, blocks any package that is in `_CRITICAL_PACKAGES` (exact names) or starts with an entry of `_CRITICAL_PREFIXES` (kernels, kernel modules, GRUB, shim), including every package the APT simulation would also remove, then finds leftover files via XDG paths, `_PKG_ALIASES` (for apps whose folder name differs from the package name), and a word-boundary match on folder names. A folder that another installed copy of the same program still uses is never offered (`_owned_by_other_copy()`, with `_installed_copies()`): `~/snap/<name>` while that snap is installed, `~/.var/app/<id>` while that Flatpak is installed, and shared folders (`~/.config/...`, `~/.<name>`) while any other copy is installed, since classic snaps use them too. If a package manager query fails, its folders are kept (fail closed).

## Testing

Tests use `tmp_path` and patch names where they are looked up, e.g. `core.fs_utils.check_sudo_status`, `core.fs_utils._PROTECTED_PREFIXES`, `modules.program_removal.get_user_home`. Patch `check_sudo_status` to return False in real-mode deletion tests; otherwise a cached sudo session makes them run `sudo rm`. Reset `state.IS_DRY_RUN` after changing it, or use `monkeypatch.setattr`.

## Status

After finishing any task (merge, delete, release, fix), update the Status section before ending.

v1.1.1 is released (2026-12-29, tag on `main` @ bb045f8). Work for v1.2.0 happens on `release/v1.2.0`.

### Open issues

- None known. Not yet tried on a real system: the zram swap cycle, a `swapoff` longer than 60 seconds, answering Yes to Command History or Trash [CHECK].

### Next steps

- v1.2.0: P0 safety fixes, then P1 bug fixes. Menu numbers must not change.
  - Done: P0 #1, RAM & Swap Reset refuses `swapoff` when used swap plus a margin does not fit in `MemAvailable`, and cycles exactly the devices in `/proc/swaps`. Not yet tried on a real zram system [CHECK].
  - Done: P0 #2, System Cache Sweeper only deletes regular files in `/tmp` whose atime, mtime and ctime are all 10+ days old, and re-checks each file right before deleting it; it skips sockets, FIFOs, symlinks, session/service entries, lock/PID files, open files and other filesystems, and skips `/tmp` entirely if open files cannot be checked.
  - Done: P0 #3, System Cache Sweeper no longer runs `apt-get autoremove -y`; it only runs `apt-get clean`.
  - Done: P0 #4, `_PKG_ALIASES` no longer lists shared vendor folders (`Google`, `mozilla`, `BraveSoftware`); tests in `tests/test_program_removal_aliases.py` fail if an alias is a shared parent or overlaps another program's alias.
  - Done: P0 #5, User Cache Sweeper no longer wipes `~/.bash_history` or the Trash with the caches; each is a separate prompt that defaults to No.
  - P0 is complete.
  - Done: P1 #6, Program Deep Removal lists APT packages in `rc` state (purged without autoremove), keeps the package manager of the entry picked, and offers a residual-only scan when no package matches.
  - Done: P1 #7, `_PKG_ALIASES` is keyed by real package names, `-stable` maps to the base folder, and the name search no longer matches other channels or forks (`-beta`, ` - OSS`). Brave, Vivaldi, Edge and Opera package names are not in this machine's APT sources [CHECK].
  - Done: P1 #8, every `apt-get autoremove` uses `--purge`; Orphaned Package Discovery lists packages from the `Remv`/`Purg` lines of `apt-get -s` instead of the `*`-marked header list.
  - Done: P1 #9, Program Deep Removal simulates `apt-get -s purge [--autoremove] <pkg>` (C locale), shows every package removed or installed, hard-blocks if any is critical, then runs that same single command.
  - Done: P1 #10, `_CRITICAL_PACKAGES` holds exact names; only `linux-image-`, `linux-modules-`, `grub-` and `shim-` are prefixes. `python3-pip`, `bash-completion`, `dbus-x11` etc. are no longer blocked; their dependents are still caught by the APT simulation. Added `ubuntu-desktop-minimal`, `ubuntu-minimal`, `shim`, `sudo-rs`, the initramfs builders (`dracut*`, `initramfs-tools*`), `systemd-boot`, `systemd-cryptsetup` and `systemd-resolved`. Old kernels in `rc` state stay blocked (P2 A).
  - Done: P1 #11, User Cache Sweeper no longer lists the nonexistent `~/snap/common/.cache`; it cleans the Firefox and Brave caches in both layouts (deb `~/.cache/...`, snap `~/snap/<app>/common/.cache/...`, the snap's `XDG_CACHE_HOME`). The rest of a snap's `common/.cache` is left alone.
  - Done: P1 #12, "Broken System Symlinks" is now "Broken Symlinks in Home Folder". Links are no longer part of the cache wipe: each is listed with its target and deleted only if picked (`ask_selection()` in `ui/terminal.py`: numbers, ranges, `all`; Enter = none), and re-checked right before deleting. Links under `~/snap` are never offered: snapd manages them and they only resolve inside the snap.
  - Done: P1 #13, Large File Finder (`_scan_large_files()`) skips nothing by default (Downloads and hidden folders included); a new prompt takes folder names to skip, or `hidden`. It uses `lstat`, lists regular files only, and does not enter folders whose `st_dev` differs from the scan root.
  - Done: P1 #14, Journal Log Vacuum validates input before calling journalctl and asks again if it is invalid. Time needs a unit and a value above zero (journalctl reads `2` as 2 seconds and `0` as no limit; `m`/`M` and seconds are refused). Size needs K/M/G/T (a bare number is bytes; `500MB` and lowercase are normalized). The time default is `2weeks`, and the screen says why.
  - Done: P1 #15, Snap Version Scrubber (`_parse_disabled_revisions()`) takes the revision from the 3rd whitespace column of `snap list --all` (a number or `x<n>`) and treats a revision as disabled only if `disabled` is one of the comma-separated Notes. The old parser would have removed active revisions of snaps whose name or version contained "disabled".
  - Done: P1 #16, `_run()` takes `timeout=`; package managers default to no limit, everything else to 60 s.
  - v1.2.0 is ready: CHANGELOG `[1.2.0] - 2026-12-30` and `__version__ = "1.2.0"` are committed on `release/v1.2.0`. Next, by the user: push, PR `release/v1.2.0` -> `main`, merge, annotated tag `v1.2.0` on the merge commit, GitHub Release. Then update this Status.
  - P1 is complete. The user tested `release/v1.2.0` on a real Ubuntu 26.04.1 machine (a separate tester session wrote `report.md`), and re-tested after the fixes below. Testing finished on 2026-12-30: 7 of 8 tests passed; 3 bugs, all fixed below.
  - Fixed from testing: bug 1, System Cache Sweeper "Archived System Logs" deleted the only copies of the install logs in `/var/log/installer` (`<name>.log.<PID>`, pointed to by `<name>.log` symlinks). `_find_dead_logs()` now skips `installer/` and never lists a file that a symlink under `/var/log` points to. Pre-existing since before v1.2.0. This machine's installer logs are already gone (3 dangling symlinks).
  - Fixed from testing: bug 2, the APT `firefox` was hard-blocked because `apt-cache rdepends` also lists packages that only Recommend it (`ubuntu-desktop-minimal`). `_get_apt_reverse_deps()` now lists only Depends/Pre-Depends, as a warning; the hard block comes only from the APT simulation.
  - Fixed from testing: bug 1 follow-up, the "Archived System Logs" description now names numbered rotations.
  - Fixed from testing: bug 3, `swapoff` in RAM & Swap Reset runs with `timeout=None` (it measured about 22 MB/s on a USB drive, so 1.3 GB of swap already passes 60 s); the screen says it can take several minutes. `swapon` keeps the default.
  - Fixed from re-testing (131866e): bug 4 (high), removing the APT `firefox` offered `~/snap/firefox`, the profile of the snap Firefox that stays installed (hidden until bug 2 was fixed). Folders of another installed copy are now kept and listed with the reason. Copies are matched by name (Flatpak: last part of the ID), so differently named copies (`google-chrome-stable` vs `com.google.Chrome`) are not recognized [CHECK].
  - Fixed from re-testing (58e7754): bug 5 (medium), a failed or timed-out `dpkg-query`, `snap list` or `flatpak list` counted as "nothing installed". `_installed_copies()` now records it in `failed`, and folders that could belong to that package manager are kept, with a warning on screen. A missing command still means nothing is installed with it.
  - Done from testing: usability notes 9, 1, 3, 5, 8, 12, and the text parts of 13, 14 and 7 (one commit each): Dry Run says "would be removed"; `ask_choice()` says what to type (`_choice_hint()`); journal explains "m"; the Dry Run vacuum question shows the limit; plain System Cache Sweeper question; RAM & Swap Reset says when swap is left alone; one-line explanations in Snap Version Scrubber and Orphaned Package Discovery; System Cache Sweeper real mode points to Dry Run.
- v2.0.0: P2 new features; update README to match.
  - Also: rotated security logs (`auth.log.*`, `btmp.*`, `fail2ban.log.*`, `ufw.log.*`) are evidence in an investigation; make them opt-in in "Archived System Logs", or keep the newest rotation.
  - Usability notes left from the v1.2.0 test (`ux-notes.md`): #2 align Large File Finder columns, #4 journal size before/after, #6 hide "Not Found" rows in User Cache Sweeper, #7 list every file in System Cache Sweeper real mode, #10 version or transitional marker for APT entries, #11 list the config files of an `rc` package (fits P2 A), and the size parts of #13 (snap revisions) and #14 (orphans).
