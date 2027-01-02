# Changelog

All notable changes to CleanX are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.1] - 2027-01-02

Hotfix for Program Deep Removal (menu option 7). A review of v1.2.0 found
that it could delete folders that hold keys and settings, and purge
packages the system needs. Upgrade is recommended. Menu numbers are
unchanged.

### Security
- No feature can delete the folders that hold every program's settings and
  caches (`~/.config`, `~/.local`, `~/.local/share`, `~/.cache`, `~/snap`,
  `~/.var`) themselves; what is inside them can still be cleaned. The
  folders that hold keys and credentials (`~/.ssh`, `~/.gnupg`, `~/.pki`,
  `~/.password-store`, `~/.local/share/keyrings`, `~/.aws`, `~/.kube`,
  `~/.docker`) and everything in them are never deleted. This holds for
  symlinks and for paths reached through a symlink. A blocked attempt
  prints `[BLOCKED]`, in Dry Run too. In v1.2.0, removing the APT package
  `gnupg` offered `~/.gnupg`, and a leftover scan for "config" offered all
  of `~/.config`.
- Program Deep Removal blocks `snapd`: purging its deb deletes every snap
  and its data, and v1.2.0 called that removal "safe". On the snap side,
  `snapd`, `bare`, `gtk-common-themes`, the base snaps (`core`, `core18`,
  `core20`, ...) and every snap whose name starts with `gnome-` or `mesa-`
  are blocked.
- More packages are critical and cannot be removed: the login screens
  (`gdm3`, `lightdm`, `sddm`), `polkitd` and `policykit-1`,
  `ca-certificates`, `cryptsetup`, `cryptsetup-initramfs`, `lvm2`,
  `flatpak`, the kernel metapackages (`linux-generic`, `linux-virtual`,
  `linux-lowlatency`, the cloud kernels, and their `-hwe-` and `-edge`
  variants), the headers metapackages (`linux-headers-generic`, ...), the
  server metapackages (`ubuntu-server`, `ubuntu-server-minimal`,
  `ubuntu-standard`) and the desktop metapackages of the Ubuntu flavours.
  Every `linux-signed-` package is blocked too. The headers of an old
  kernel can still be removed. Before,
  `gdm3` and `ca-certificates` were blocked only when their removal also
  took `ubuntu-desktop-minimal`, and `polkitd` was not blocked at all.

### Changed
- Program Deep Removal matches leftover folders by their whole name, case
  ignored, or by the alias list. It no longer offers folders whose name
  only contains the program's name: removing `code` offered
  `~/.config/claude-code`, and `chromium` offered `ungoogled-chromium`.
  Protected folders are shown as "protected, never deleted" instead.
- Leftovers are no longer deleted all at once with one Yes. They are
  numbered, you pick which ones go (e.g. `1 3`, `2-4`, `all`; Enter =
  none), the chosen paths are shown in full with their count and total,
  and a last question, which defaults to No, asks whether to delete them
  for good.
- Snaps are removed with `snap remove` instead of `snap remove --purge`,
  so snapd keeps its automatic snapshot of the snap's data. The screen
  says how to get it back (`snap saved <name>`, then
  `sudo snap restore <set-id> <name>`).
- When no installed package depends on the one being removed, the screen
  says so instead of "Safe to remove"; the APT simulation decides what is
  safe.

## [1.2.0] - 2026-12-30

Safety and correctness fixes. Menu numbers are unchanged. Tested on a real
Ubuntu 26.04.1 install before release.

### Security
- RAM & Swap Reset refuses to turn swap off when the swap in use plus a
  safety margin (10% of RAM, at least 512 MB) does not fit in available
  memory, and skips the swap cycle when no swap is in use. It turns back on
  exactly the devices it turned off, with their priority, including zram and
  swap not listed in `/etc/fstab`.
- System Cache Sweeper no longer empties `/tmp`. It deletes only regular files
  whose access, modification and change times are all at least 10 days old,
  and skips sockets, FIFOs, symlinks, session and service entries, lock and
  PID files, open files and other filesystems. Each file is checked again
  right before it is deleted, and `/tmp` is skipped if open files cannot be
  checked.
- System Cache Sweeper no longer runs `apt-get autoremove -y`; it only runs
  `apt-get clean`.
- Program Deep Removal no longer treats shared vendor folders
  (`~/.config/Google`, `~/.mozilla`, `~/.config/BraveSoftware`) as leftovers
  of a single program.
- Program Deep Removal no longer offers folders that another installed copy of
  the same program still uses: removing the APT `firefox` could offer
  `~/snap/firefox`, the profile of the Firefox snap. `~/snap/<name>`, `~/.var/app/<id>` and the
  shared config folders are kept while another copy is installed.
  If the list of installed snaps, APT packages or Flatpak apps cannot be read,
  the folders that could belong to them are kept, and the screen says why.
- Program Deep Removal simulates the purge first, shows every package APT
  would remove or install, blocks if any of them is critical, and then runs
  that same command.
- Critical packages are matched by exact name, plus prefixes only for kernel
  images, kernel modules, GRUB and shim. Newly protected: `ubuntu-minimal`,
  `ubuntu-desktop-minimal`, `shim`, `sudo-rs`, the initramfs builders
  (`dracut`, `initramfs-tools`), `systemd-boot`, `systemd-cryptsetup` and
  `systemd-resolved`.
- Snap Version Scrubber could try to remove the active revision of a snap
  whose name or version contained "disabled". It now reads the revision and
  Notes columns of `snap list --all`.

### Added
- Program Deep Removal finds packages that were removed but still have
  config files (`rc` state) and purges them, and offers a leftover-files-only
  scan when no package matches.
- User Cache Sweeper cleans the Firefox and Brave caches of snap installs
  (`~/snap/<app>/common/.cache/...`).
- Large File Finder asks which folder names to skip (or `hidden`).
- Tests for every change in this release: 335 tests, up from 16.

### Changed
- User Cache Sweeper no longer deletes `~/.bash_history` or the Trash with
  the caches; each has its own prompt that defaults to No.
- "Broken System Symlinks" is now "Broken Symlinks in Home Folder". Links are
  no longer deleted with the caches: each one is listed with its target and
  deleted only if you pick it. Links that snapd manages under `~/snap` are
  never listed.
- Large File Finder scans Downloads and hidden folders by default and does
  not cross into other filesystems.
- Journal Log Vacuum keeps 2 weeks by default (was 3 days).
- `apt-get autoremove` always uses `--purge`.
- Program Deep Removal no longer blocks packages that only share a name
  prefix with a critical one (`python3-pip`, `bash-completion`, `dbus-x11`).
- In Dry Run, RAM & Swap Reset says "Dry run complete. Nothing was changed."
  and skips the after snapshot.
- Clearer screens, from usability notes of the v1.2.0 test:
  - An invalid menu choice says what to type, e.g. "Please choose 0, 1 or 2.".
  - Program Deep Removal says "would be removed. Nothing was changed." in Dry Run.
  - Journal Log Vacuum explains why `1m` is refused and shows the limit in
    the Dry Run question.
  - System Cache Sweeper asks "Delete all the cache files listed above?" and,
    in real mode, points to Dry Run to see every file.
  - RAM & Swap Reset says when swap is left alone ("Clear the page cache only?
    Swap will not be touched.", "Done. Swap was not changed.").
  - Snap Version Scrubber says the current versions stay and `snap revert` to
    the removed ones will no longer work.
  - Orphaned Package Discovery explains what an orphaned package is.

### Fixed
- System Cache Sweeper deleted the Ubuntu installation logs in
  `/var/log/installer` (named `<name>.log.<number>`, the only copies) as if
  they were old rotated logs. That folder is now skipped, and a log file that
  a symlink in `/var/log` points to is never deleted.
- Package removals and snap operations are no longer killed after 60 seconds
  and reported as failed; package managers now run without a time limit.
- RAM & Swap Reset no longer stops `swapoff` after 60 seconds; on a slow drive
  moving a few GB back into RAM takes minutes.
- Program Deep Removal no longer blocks a package because a critical package
  only recommends it (the APT `firefox` and `ubuntu-desktop-minimal`). Only
  packages that APT would really remove can block a removal.
- The "Archived System Logs" description now says that numbered rotations
  (`.1`) are included.
- Journal Log Vacuum checks the time or size limit before calling
  `journalctl`, which read `2` as 2 seconds, `1m` as 1 minute, `0` as no limit
  and a size without a unit as bytes.
- Orphaned Package Discovery lists every package that `apt-get autoremove`
  would remove.
- Program Deep Removal keeps the package manager of the entry you picked and
  no longer matches other channels or forks of a program (`-beta`, ` - OSS`)
  when searching for leftovers.

### Removed
- The "Snap Execution Cache" entry of User Cache Sweeper, which pointed at
  `~/snap/common/.cache`, a folder snapd never creates.

## [1.1.1] - 2026-12-29

No change to what CleanX deletes or which commands it runs.

### Added
- pytest suite (16 tests) for the deletion guard (`delete_path_content()`,
  `_is_protected_path()`) and residual discovery in Program Deep Removal.
- GitHub Actions CI that runs pytest and Ruff on pushes and pull requests to `main`.
- Ruff linter and `ruff.toml`.
- `CLAUDE.md` with architecture notes and project status.

### Changed
- Redesigned main menu and a compact startup banner that shows the version.

### Fixed
- APT/dpkg output is now parsed in the C locale, so reverse-dependency checks
  in Program Deep Removal and orphan detection work on non-English systems.
- Large & Aged File Radar computes file age with timezone-aware datetimes.
- All Ruff lint errors.

### Removed
- Stray editor swap file from `tests/`; `*.swp` is now ignored.

## [1.1.0] - 2026-09-11

### Changed
- Split the single-file `main.py` into `ui/`, `core/` and `modules/`,
  with no behavior change to any feature.

### Fixed
- Broken symlinks were never deleted by the User Cache Sweeper, because
  `path.exists()` is false for a broken symlink.

### Security
- `core/fs_utils.py` now enforces the safety guarantees that the README
  described but the code did not implement:
  - Refuses to delete anything under `/etc`, `/usr`, `/bin`, `/sbin`,
    `/lib*`, `/boot`, `/proc`, `/sys` or `/dev`.
  - Refuses to remove the user's home directory itself.
  - Resolves symlinks before the check, so a symlink cannot redirect a
    deletion into a protected path.
- Dry Run shows `[BLOCKED]` for protected paths instead of claiming they
  would be deleted.

## [1.0.0] - 2026-06-15

### Added
- User Cache Sweeper: browser caches (Firefox, Chrome, Brave), VS Code,
  npm, Snap caches and `__pycache__` folders.
- System Cache Sweeper: APT archives, systemd core dumps, archived logs and `/tmp`.
- Snap Version Scrubber for disabled Snap revisions.
- Orphaned Package Discovery through `apt-get autoremove`.
- Large & Aged File Radar with size, age and path filters.
- Journal Log Vacuum by time or size.
- Program Deep Removal for APT, Snap and Flatpak packages, with
  reverse-dependency checks and residual file cleanup.
- RAM & Swap Reset.
- Dry Run mode that simulates every operation.

[Unreleased]: https://github.com/NasserS12/CleanX/compare/v1.2.1...HEAD
[1.2.1]: https://github.com/NasserS12/CleanX/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/NasserS12/CleanX/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/NasserS12/CleanX/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/NasserS12/CleanX/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/NasserS12/CleanX/releases/tag/v1.0.0
