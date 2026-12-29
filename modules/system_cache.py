"""Module [2]: System Cache Sweeper."""
import os
import stat
import subprocess
import time
from pathlib import Path

from core import state
from core.fs_utils import (
    _find_dead_logs,
    _run,
    delete_path_content,
    format_size,
    print_described_table,
    scan_described_paths,
)
from ui.colors import CYAN, GREEN, RED, RESET, YELLOW
from ui.terminal import ask_yes_no, center_print, clear_screen, header, wait_for_enter

_TMP_ROOT = Path("/tmp")
# Same age as Ubuntu's own /tmp rule (`q /tmp 1777 root root 10d`).
_TMP_MIN_AGE_DAYS = 10
# Top-level /tmp entries that belong to live sessions and services:
# X11/ICE sockets and X lock files, systemd PrivateTmp, snap private
# tmp, ssh-agent, tmux, Kerberos tickets, D-Bus, PulseAudio, PostgreSQL.
_TMP_SKIP_PREFIXES = (
    ".X", ".ICE-unix", ".XIM-unix", ".font-unix", ".Test-unix",
    "systemd-private-", "snap-private-tmp", "ssh-", "tmux-",
    "krb5cc_", "dbus-", "pulse-", ".s.PGSQL.",
)
# Lock and PID files are often not held open but still in use.
_TMP_SKIP_SUFFIXES = (".lock", "-lock", ".pid")


def _scan_proc_open_paths(root: Path) -> tuple[set[str], bool]:
    """Paths under `root` that some process has open or mapped, read
    from /proc/<pid>/fd and /proc/<pid>/maps. The flag is True when
    some process could not be inspected (not running as root)."""
    prefix = os.path.realpath(root)
    under = (prefix, prefix + "/")
    paths: set[str] = set()
    blind = False
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        base = f"/proc/{pid}"
        try:
            for fd in os.listdir(f"{base}/fd"):
                try:
                    target = os.readlink(f"{base}/fd/{fd}")
                except OSError:
                    continue
                if target == prefix or target.startswith(under[1]):
                    paths.add(target)
            with open(f"{base}/maps") as fh:
                for line in fh:
                    parts = line.split(None, 5)
                    if len(parts) == 6 and parts[5].strip().startswith(under[1]):
                        paths.add(parts[5].strip())
        except PermissionError:
            blind = True
        except OSError:
            continue  # the process exited while we looked
    return paths, blind


def _open_paths_lsof(root: Path) -> set[str] | None:
    """Ask lsof (as root, without a password prompt) which files under
    `root` are open. None if that cannot be determined."""
    try:
        r = subprocess.run(
            ["sudo", "-n", "lsof", "-w", "-nP", "-Fn", "+D", str(root)],
            capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    # lsof exits 1 both for "nothing open" and for errors; errors write to stderr.
    if r.returncode not in (0, 1) or r.stderr.strip():
        return None
    return {line[1:] for line in r.stdout.splitlines() if line.startswith("n")}


def _open_paths(root: Path) -> set[str] | None:
    """Every path under `root` currently open by any process, or None
    if not every process could be checked."""
    paths, blind = _scan_proc_open_paths(root)
    if not blind:
        return paths
    return _open_paths_lsof(root)


def _find_stale_tmp_files(root: Path) -> tuple[list[Path], int]:
    """Regular files under `root` not read or modified for
    _TMP_MIN_AGE_DAYS, skipping sockets, FIFOs, symlinks, directories,
    live session/service entries, lock/PID files, open files and other
    filesystems. Finds nothing if open files cannot be checked."""
    open_now = _open_paths(root)
    if open_now is None:
        center_print(f"{YELLOW}  [!] Could not check which files in {root} are open. Skipping {root}.{RESET}")
        return [], 0
    cutoff = time.time() - _TMP_MIN_AGE_DAYS * 24 * 60 * 60
    try:
        root_dev = os.lstat(root).st_dev
    except OSError:
        return [], 0

    found: list[Path] = []
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        top = dirpath == str(root)
        kept = []
        for d in dirnames:
            if top and d.startswith(_TMP_SKIP_PREFIXES):
                continue
            try:
                if os.lstat(os.path.join(dirpath, d)).st_dev == root_dev:
                    kept.append(d)
            except OSError:
                pass
        dirnames[:] = kept
        for name in filenames:
            if (top and name.startswith(_TMP_SKIP_PREFIXES)) or name.endswith(_TMP_SKIP_SUFFIXES):
                continue
            path = os.path.join(dirpath, name)
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            if max(st.st_atime, st.st_mtime) > cutoff:
                continue
            if os.path.realpath(path) in open_now:
                continue
            found.append(Path(path))
            total += st.st_size
    return found, total


def manage_system_cache() -> None:
    clear_screen(); header("System Cache Sweeper")
    if not state.HAS_SUDO_PERM:
        center_print(f"{RED}  [✗] Error: This option requires Sudo privileges.{RESET}"); wait_for_enter(); return
    targets = [
        {"label": "APT Package Archives", "path": "/var/cache/apt/archives", "desc": "Local repository of downloaded .deb installer files.", "is_important": True},
        {"label": "Systemd Crash Core Dumps", "path": "/var/lib/systemd/coredump", "desc": "Massive frozen snapshots of crashed applications.", "is_important": True},
        {"label": "Manual Page Cache", "path": "/var/cache/man", "desc": "Pre-rendered manual pages for system documentation.", "is_important": False},
        {"label": "Apache2 Server Cache", "path": "/var/cache/apache2", "desc": "Temporary web server assets and module caches.", "is_important": False},
        {"label": "App Store Info Cache", "path": "/var/cache/app-info", "desc": "Ubuntu Software metadata and catalog icons.", "is_important": False},
        {"label": "Software Catalog Cache", "path": "/var/cache/swcatalog", "desc": "AppStream software metadata for Linux repositories.", "is_important": False},
    ]
    center_print(f"{CYAN}  [*] Scanning architectural system cache paths...{RESET}\n")
    results = scan_described_paths(targets)
    dead_logs, logs_size = _find_dead_logs(Path("/var/log"))
    old_tmp, tmp_size = _find_stale_tmp_files(_TMP_ROOT)
    results.append({"label": "Old Temporary Files (/tmp)", "path": old_tmp, "desc": f"Files in /tmp unused for {_TMP_MIN_AGE_DAYS}+ days. Sockets, session folders and open files are kept.", "is_important": True, "exists": bool(old_tmp), "size_bytes": tmp_size, "size_fmt": format_size(tmp_size), "is_list": True})
    results.append({"label": "Archived System Logs", "path": dead_logs, "desc": "Old versions of system logs (.gz and .old) no longer in use.", "is_important": False, "exists": bool(dead_logs), "size_bytes": logs_size, "size_fmt": format_size(logs_size), "is_list": True})
    total = print_described_table(results)
    if total == 0:
        center_print(f"{GREEN}  [✓] Clean: System engine caches are empty.{RESET}"); wait_for_enter(); return

    if state.IS_DRY_RUN:
        center_print(f"{YELLOW}  [i] DRY RUN ACTIVE. No system files will be deleted — simulation only.{RESET}")
    else:
        center_print(f"{RED}  [!] WARNING: PURGE IS PERMANENT. System files will be lost.{RESET}")

    prompt = "Purge all listed systemic core engines and cache layouts?" if not state.IS_DRY_RUN else "Simulate systemic purge?"
    if not ask_yes_no(f"{YELLOW}  [?] {prompt}{RESET}"):
        print(); center_print(f"{YELLOW}  [-] Aborted: Core systemic architecture preserved safely.{RESET}"); wait_for_enter(); return
    print(); center_print(f"{CYAN}  [1/2] Pruning systemic package databases...{RESET}")
    _run(['apt-get', 'clean'], True); _run(['apt-get', 'autoremove', '-y'], True)
    center_print(f"    [{GREEN}✓{RESET}]  APT cleanup complete")
    center_print(f"{CYAN}  [2/2] Executing deep deployment scrub routines...{RESET}")
    for r in results:
        if r["exists"] and "APT" not in r["label"]:
            paths = r["path"] if r.get("is_list") else [r["path"]]
            for t in paths: delete_path_content(Path(t), delete_root=False)
            center_print(f"    [{GREEN}✓{RESET}]  {r['label']}")

    msg = "System structural caches purged successfully." if not state.IS_DRY_RUN else "Dry run complete. No system files were removed."
    print(); center_print(f"{GREEN}  [✓] Success: {msg}{RESET}")
    wait_for_enter()
