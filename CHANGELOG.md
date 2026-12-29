# Changelog

All notable changes to CleanX are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

[Unreleased]: https://github.com/NasserS12/CleanX/compare/v1.1.1...HEAD
[1.1.1]: https://github.com/NasserS12/CleanX/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/NasserS12/CleanX/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/NasserS12/CleanX/releases/tag/v1.0.0
