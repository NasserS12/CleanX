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
  - Symlinks skip the system-path check because only the link is removed. Broken symlinks need `is_symlink()`, since `exists()` is False for them.
  - The home directory is protected by exact match only. Don't add `/root` or the home directory to `_PROTECTED_PREFIXES`; that would block cleaning `~/.cache`.
  - Inside home, `_is_protected_home_path()` (also for symlinks) refuses `_HOME_TOP_FOLDERS` themselves (`~/.config`, `~/.local`, `~/.local/share`, `~/.cache`, `~/snap`, `~/.var`; their contents stay cleanable) and `_HOME_SECRET_FOLDERS` with everything in them (`~/.ssh`, `~/.gnupg`, `~/.pki`, `~/.password-store`, `~/.local/share/keyrings`, `~/.aws`, `~/.kube`, `~/.docker`).
- **Mutating commands go through `_run(cmd, use_sudo)`**, which handles Dry Run and returns a bool. It discards output. Package managers (`apt-get`, `apt`, `dpkg`, `snap`, `flatpak`) run without a time limit; everything else gets 60 seconds unless the caller passes `timeout=` (seconds, or `None` for no limit). Read-only queries call `subprocess` directly, and so still run in Dry Run.
- **Parsing apt/dpkg output:** pass `env=_apt_env()` to force the C locale; otherwise matching English text silently fails on localized systems.
- **Home directory:** use `get_user_home()`, not `Path.home()`, so `sudo python3 main.py` targets the invoking user (`SUDO_USER`).
- **Circular import:** `core/sudo.py` imports `app_logo` from `main` inside `attempt_elevation()`. Keep it local.

### Program removal (`modules/program_removal.py`)

This is the most complex module. It searches APT/Snap/Flatpak, blocks any package that is in `_CRITICAL_PACKAGES` (exact names) or starts with an entry of `_CRITICAL_PREFIXES` (kernels, kernel modules, signed images, kernel metapackage variants, GRUB, shim), including every package the APT simulation would also remove; snaps are also blocked by `_is_critical_snap()` (snapd, `bare`, `core` plus digits, `gnome-*`, `mesa-*`, `gtk-common-themes`). It then finds leftover files via XDG paths and `_PKG_ALIASES` (for apps whose folder name differs from the package name), by whole folder name with case ignored; there is no partial match. Protected folders are never offered. The user picks leftovers with `ask_selection()` and confirms the chosen paths (default No). Snaps are removed without `--purge`, so snapd keeps its automatic snapshot. A folder that another installed copy of the same program still uses is never offered (`_owned_by_other_copy()`, with `_installed_copies()`): `~/snap/<name>` while that snap is installed, `~/.var/app/<id>` while that Flatpak is installed, and shared folders (`~/.config/...`, `~/.<name>`) while any other copy is installed, since classic snaps use them too. If a package manager query fails, its folders are kept (fail closed).

## Testing

Tests use `tmp_path` and patch names where they are looked up, e.g. `core.fs_utils.check_sudo_status`, `core.fs_utils._PROTECTED_PREFIXES`, `modules.program_removal.get_user_home`. Patch `check_sudo_status` to return False in real-mode deletion tests; otherwise a cached sudo session makes them run `sudo rm`. Reset `state.IS_DRY_RUN` after changing it, or use `monkeypatch.setattr`.

## Status

After finishing any task (merge, delete, release, fix), update the Status section before ending.

v1.2.0 is released (2026-12-30, annotated tag on `main` @ 7033b3f, the merge of PR #4; GitHub Release "CleanX v1.2.0: safety fixes" is Latest; CI passed). What changed is in `CHANGELOG.md`.

v1.2.1 hotfix is ready on `hotfix/v1.2.1` (from `main` @ 7033b3f), not pushed. A review of option 7 found critical bugs in v1.2.0; fixed one commit each: A home guard (top-level and secret folders), B snapd and base snaps critical, C exact leftover names plus a choice per folder, D `snap remove` without `--purge` and a restore hint, E more critical packages (headers and server metapackages by exact name) and the `linux-signed-` prefix, F no "Safe to remove" before the APT simulation. CHANGELOG `[1.2.1] - 2027-01-02` and `__version__ = "1.2.1"` are committed. Next, by the user: push, PR `hotfix/v1.2.1` -> `main`, merge, tag `v1.2.1`, GitHub Release; then merge `main` into `dev` (CLAUDE.md will conflict: keep this version, with `dev`'s CI line). The sidebar UI work (`feature/sidebar-ui`) was deleted by the user and is not continued.

### Open issues

- Not yet tried on a real system: the zram swap cycle, a `swapoff` longer than 60 seconds, answering Yes to Command History or Trash in User Cache Sweeper, Flatpak removal, and the deb versions of Brave, Vivaldi, Edge and Opera (their package names are not in this machine's APT sources) [CHECK].
- Program Deep Removal, left for v2.0.0 from the v1.2.1 review: G, a single search match is chosen without asking (typing "ssh" picks `ssh-import-id`); H, `flatpak uninstall` always runs with sudo, so a per-user Flatpak may not be the one removed [CHECK].
- v1.2.1 not yet tried on a real system: `snap remove` without `--purge` saving the snapshot, and `snap restore` after it [CHECK].
- Program Deep Removal recognizes copies of one program by name only (Flatpak: last part of the ID), so `google-chrome-stable` and `com.google.Chrome` count as different programs [CHECK].

### Next steps

- v2.0.0: new features (P2). Menu numbers and default behavior may change; update the README (menu list, safety section, Dry Run notes) to match.
  - Workflow: one branch per feature, made from up-to-date `dev` (for example `feature/residual-config-purge`). Each feature is merged into `dev` with its own PR, after CI passes. `dev` is merged into `main` only when v2.0.0 is complete; then CHANGELOG, version bump, tag and GitHub Release, as for v1.2.0.
  - Within a feature: one item at a time, failing test first, small commits, pytest and Ruff before every commit. The user pushes, opens and merges PRs, tags and releases; ask before any of those.
  - A. Residual Config Purge: list `rc` packages (`dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n'`), always exclude and show as protected `grub*` and `shim*`, purge all or a selection. The user's 38 `rc` packages are test data: use them as mocked fixtures, never purge them. Old kernels in `rc` state are blocked today by the `linux-image-`/`linux-modules-` prefixes; ask the user before allowing them here [CHECK]. Also list each package's config files (usability note 11).
  - B. Orphaned user-folder finder: compare `~/.config`, `~/.local/share` and `~/.cache` with installed APT/Snap/Flatpak packages and binaries on PATH, with an allowlist of desktop/system entries (dconf, gtk-*, gnome-*, autostart, systemd, pulse, ibus, menus, user-dirs.*, mimeapps.list, monitors.xml, ...). Only suggest ("likely orphaned" / "unknown") with sizes; never auto-delete.
  - C. Deleted-but-open files: list them (`lsof +L1` or `/proc/*/fd`) with process name, PID and size; suggest restarting the process, never kill anything.
  - D. Snap retention: show the size of each old revision (`/var/lib/snapd/snaps/<name>_<rev>.snap`) before asking (also usability note 13), and afterwards offer `snap set system refresh.retain=2`.
  - E. Move to Trash for anything under the home folder (`gio trash` or the freedesktop Trash spec), so user-space deletions can be undone. Must still go through `delete_path_content()`'s guard.
  - F. Per-item selection in User Cache Sweeper [1] and System Cache Sweeper [2] (reuse `ask_selection()`); covers usability notes 6 (hide "Not Found" rows) and 7 (list every file in real mode).
  - G. Audit log: append every real deletion and mutating command, with a timestamp, under `~/.local/state/cleanx/`.
  - Rotated security logs (`auth.log.*`, `btmp.*`, `fail2ban.log.*`, `ufw.log.*`) are evidence in an investigation: make them opt-in in "Archived System Logs", or keep the newest rotation.
  - Usability notes left from the v1.2.0 test (`ux-notes.md`): 2 (align Large File Finder columns), 4 (journal size before and after), 10 (version or "transitional" marker for APT entries such as `firefox`), and the total size of the orphans (14). Notes 6, 7, 11 and 13 are covered by F, A and D above.
