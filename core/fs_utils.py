"""Shared filesystem utilities: size formatting, scanning, safe
execution wrapper (dry-run aware), and deletion helpers.

Used by nearly every feature module.
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

from core import state
from core.sudo import check_sudo_status, get_user_home
from ui.colors import BOLD, DIM, GREEN, RED, RESET, YELLOW
from ui.terminal import _divider, center_print

# Directories that must never be deleted, no matter what feature or
# scan produced the path. Checked against the *resolved* path (i.e.
# after following any symlink), so a symlink planted inside an
# otherwise-allowed cache directory that points into one of these
# cannot be used to smuggle a deletion into a protected location.
#
# NOTE: the user's home directory (which is /root when running as
# real root with no SUDO_USER) is deliberately NOT in this list — it
# is protected separately, as an exact match only, in
# _is_protected_path() below. If "/root" were listed here with
# prefix-matching, it would block cleaning ~/.cache, ~/.config, etc.
# for a real-root session, defeating the User Cache Sweeper feature.
#
# This is the actual implementation backing the "Built-in Safety"
# claims in README.md — see that file for the user-facing description.
_PROTECTED_PREFIXES: tuple[str, ...] = (
    "/etc", "/usr", "/bin", "/sbin",
    "/lib", "/lib32", "/lib64",
    "/boot", "/proc", "/sys", "/dev",
)


def _is_protected_path(path: Path) -> bool:
    """True if `path` (after resolving symlinks) is a critical OS
    directory or the user's own home directory.

    Only meant to guard deletion of REAL files/directories. Deleting a
    symlink itself never touches whatever it points to, so callers
    should skip this check when the target being removed is a
    symlink (see delete_path_content below).
    """
    try:
        resolved = path.resolve()
    except Exception:
        resolved = path
    resolved_str = str(resolved)

    if resolved_str == str(get_user_home()):
        return True

    return any(
        resolved_str == prefix or resolved_str.startswith(prefix + "/")
        for prefix in _PROTECTED_PREFIXES
    )

# Inside the user's home folder. These folders hold the settings, data
# and caches of every program: what is inside them may be deleted, the
# folder itself never.
_HOME_TOP_FOLDERS: tuple[str, ...] = (
    ".config", ".local", ".local/share", ".cache", "snap", ".var",
)

# Keys, passwords and credentials: neither the folder nor anything in
# it is ever deleted.
_HOME_SECRET_FOLDERS: tuple[str, ...] = (
    ".ssh", ".gnupg", ".pki", ".password-store", ".local/share/keyrings",
    ".aws", ".kube", ".docker",
)


def _is_protected_home_path(path: Path) -> bool:
    """True if `path` is one of _HOME_TOP_FOLDERS, or a secret folder or
    anything in it. Unlike _is_protected_path() this also applies to
    symlinks: a link named ~/.ssh is checked by its own place (its
    parent folders resolved), a real file by that and by where it really
    is, so a link in ~/.cache cannot be used as a way into ~/.ssh."""
    home = get_user_home()
    try:
        forms = {path.parent.resolve() / path.name}
    except Exception:
        forms = {path}
    if not path.is_symlink():
        try:
            forms.add(path.resolve())
        except Exception:
            pass

    def places(rel: str) -> set[Path]:
        p = home / rel
        try:
            return {p, p.resolve()}
        except Exception:
            return {p}

    for rel in _HOME_TOP_FOLDERS:
        if forms & places(rel):
            return True
    for rel in _HOME_SECRET_FOLDERS:
        for secret in places(rel):
            if any(f == secret or f.is_relative_to(secret) for f in forms):
                return True
    return False


def _apt_env() -> dict:
    """Copy of the current environment with the locale forced to C.

    apt/dpkg translate their output based on the system locale, so
    code that matches literal English phrases in that output (e.g.
    "Reverse Depends:") silently gets nothing on a non-English
    system. Passing this env to subprocess calls forces English
    output regardless of the user's configured locale.
    """
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env

def _parse_simulated_removals(out: str) -> list[str]:
    """Package names from the "Remv <pkg>" / "Purg <pkg>" lines of an
    `apt-get -s` run in the C locale. Unlike the "will be REMOVED"
    list, these lines are one package each and carry no "*" marker."""
    return [line.split()[1] for line in out.splitlines()
            if line.startswith(("Remv ", "Purg ")) and len(line.split()) > 1]


def _parse_simulated_installs(out: str) -> list[str]:
    """Package names from the "Inst <pkg>" lines of an `apt-get -s` run."""
    return [line.split()[1] for line in out.splitlines()
            if line.startswith("Inst ") and len(line.split()) > 1]


def format_size(b: int) -> str:
    if b <= 0:
        return "0 B"
    size = float(b)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0:
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} PB"


def _walk_size(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file() and not path.is_symlink():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    try:
        out = subprocess.run(["du", "-sb", str(path)], capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            return int(out.stdout.split()[0])
    except Exception:
        pass
    total = 0
    try:
        for f in path.rglob("*"):
            if f.is_file() and not f.is_symlink():
                try:
                    total += f.stat().st_size
                except OSError:
                    pass
    except Exception:
        pass
    return total


def scan_described_paths(targets: list[dict]) -> list[dict]:
    for t in targets:
        p    = Path(t["path"])
        size = _walk_size(p) if p.exists() else 0
        t.update({
            "size_bytes": size,
            "size_fmt":   format_size(size),
            "exists":     p.exists(),
        })
    return targets


def print_described_table(targets: list[dict], title: str = "") -> int:
    if title:
        center_print(f"{BOLD}{title}{RESET}")
        print()
    total = 0
    for t in targets:
        if t["exists"]:
            status = f"{YELLOW}{BOLD}{t['size_fmt']}{RESET}"
        else:
            status = f"{DIM}Not Found{RESET}"

        importance = f"{RED}{BOLD}[IMPORTANT]{RESET} " if t.get("is_important") else ""
        center_print(f"  {DIM}→{RESET}  {t['label']:<32}  {status}")
        center_print(f"     {DIM}{importance}{t['desc']}{RESET}")
        print()

        if t["exists"]:
            total += t["size_bytes"]

    _divider()
    color = GREEN if total == 0 else YELLOW
    center_print(f"  Total footprint:  {color}{BOLD}{format_size(total)}{RESET}")
    print()
    return total


_RUN_TIMEOUT = 60

# Killing one of these halfway can leave packages unpacked but not
# configured, and a large purge or snap refresh can take minutes, so
# they get no time limit unless the caller passes one.
_PACKAGE_MANAGERS = frozenset({"apt-get", "apt", "dpkg", "snap", "flatpak"})

_DEFAULT = object()


def _run(cmd: list[str], use_sudo: bool = False, timeout: float | None | object = _DEFAULT) -> bool:
    """Run a mutating command (or only print it in Dry Run); True on
    exit status 0. `timeout` is in seconds, None for no limit; by
    default package managers have no limit and everything else gets
    _RUN_TIMEOUT. A command that times out is killed and counts as
    failed."""
    if use_sudo and cmd[0] != 'sudo':
        cmd = ['sudo'] + cmd
    if timeout is _DEFAULT:
        program = cmd[1] if cmd[0] == 'sudo' and len(cmd) > 1 else cmd[0]
        timeout = None if program in _PACKAGE_MANAGERS else _RUN_TIMEOUT
    if state.IS_DRY_RUN:
        center_print(f"    {DIM}[DRY RUN] Would execute: {' '.join(cmd)}{RESET}")
        return True
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return r.returncode == 0
    except Exception:
        return False


def _perform_single_delete(path: Path, sudo: bool) -> bool:
    """Delete one filesystem entry (file, symlink, or directory),
    applying the protected-path check and Dry Run reporting in the
    correct order: protection is checked FIRST, so Dry Run output
    accurately shows [BLOCKED] for protected paths instead of
    claiming they'd be deleted.
    """
    is_link = path.is_symlink()
    if _is_protected_home_path(path) or (not is_link and _is_protected_path(path)):
        center_print(f"    {RED}[BLOCKED] Refusing to delete protected path: {path}{RESET}")
        return False

    if state.IS_DRY_RUN:
        kind = "symlink" if is_link else ("file" if path.is_file() else "directory")
        center_print(f"    {DIM}[DRY RUN] Would delete {kind}: {path}{RESET}")
        return True

    if is_link or path.is_file():
        if sudo: return _run(['rm', '-f', str(path)], use_sudo=True)
        path.unlink(); return True
    else:
        if sudo: return _run(['rm', '-rf', str(path)], use_sudo=True)
        shutil.rmtree(path, ignore_errors=True); return True


def delete_path_content(path: Path, delete_root: bool = False) -> bool:
    # NOTE: `path.exists()` follows symlinks, so it returns False for a
    # BROKEN symlink (one whose target is missing) even though the
    # symlink itself is still there on disk. Without the extra
    # `or path.is_symlink()` check, this function would silently no-op
    # on every broken symlink passed to it — which is exactly the
    # "Broken Symlinks in Home Folder" cleanup's main use case. This
    # was a pre-existing bug in the original single-file version,
    # discovered while testing the protected-path fix below.
    if not path.exists() and not path.is_symlink():
        return True
    sudo = False if state.IS_DRY_RUN else check_sudo_status()
    try:
        if path.is_file() or path.is_symlink():
            return _perform_single_delete(path, sudo)
        if delete_root:
            return _perform_single_delete(path, sudo)
        ok = True
        for child in path.iterdir():
            try:
                ok &= _perform_single_delete(child, sudo)
            except OSError:
                ok = False
        return ok
    except PermissionError:
        return False


def _find_recursive_targets(root: Path, name_pattern: str, skip_folders: set[str] | None = None) -> tuple[list[Path], int]:
    if skip_folders is None:
        skip_folders = {'.cache', '.local', '.git', 'venv', '.venv', 'node_modules', 'Downloads'}
    found: list[Path] = []
    total_size = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip_folders and not d.startswith('.')]
        if name_pattern == "__pycache__":
            if "__pycache__" in dirnames:
                p = Path(dirpath) / "__pycache__"
                found.append(p)
                total_size += _walk_size(p)
        else:  # Generic file search (like broken symlinks)
            for f in filenames:
                fp = Path(dirpath) / f
                if fp.is_symlink() and not fp.exists():
                    found.append(fp)
    return found, total_size


# Folders under the log root that are never scanned for old logs. The
# Ubuntu installer writes <name>.log.<PID> files there: the only copy of
# the install logs, which only look like rotated logs.
_LOG_SKIP_DIRS = frozenset({"installer"})


def _find_dead_logs(root: Path) -> tuple[list[Path], int]:
    """Old rotated logs under `root` (names ending in .gz, .<number> or
    .old). Regular files only. A file that a symlink under `root` points
    to is still someone's current log and is never listed, whatever its
    name, and nothing in _LOG_SKIP_DIRS is listed."""
    pattern = re.compile(r'.*\.(gz|\d+|old)$')
    candidates: list[Path] = []
    link_targets: set[Path] = set()
    try:
        for f in root.rglob("*"):
            if f.is_symlink():
                try:
                    link_targets.add(f.resolve())
                except (OSError, RuntimeError):
                    pass
                continue
            rel = f.relative_to(root).parts
            if rel[0] in _LOG_SKIP_DIRS:
                continue
            if f.is_file() and pattern.match(f.name):
                candidates.append(f)
    except Exception: pass
    found: list[Path] = []
    total = 0
    for f in candidates:
        try:
            if f.resolve() in link_targets:
                continue
            total += f.stat().st_size
        except OSError:
            continue
        found.append(f)
    return found, total
