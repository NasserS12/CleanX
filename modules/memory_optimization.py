"""Module [8]: Engine Optimization — RAM Cache & Swap Reset."""
import re
import subprocess
from pathlib import Path

from core import state
from core.fs_utils import _run, format_size
from ui.colors import BOLD, CYAN, DIM, GREEN, RED, RESET, WHITE, YELLOW
from ui.terminal import (
    _divider,
    ask_yes_no,
    center_print,
    clear_screen,
    header,
    wait_for_enter,
)

_MEMINFO_PATH = Path("/proc/meminfo")
_SWAPS_PATH = Path("/proc/swaps")

# RAM that must still be free after all used swap has moved back into
# RAM: the larger of 512 MiB and 10% of total RAM (values in kB).
_MIN_MARGIN_KB = 512 * 1024
_MARGIN_FRACTION = 0.10


def _read_meminfo() -> dict[str, int]:
    """Values of /proc/meminfo in kB, keyed by field name."""
    info: dict[str, int] = {}
    for line in _MEMINFO_PATH.read_text().splitlines():
        key, _, rest = line.partition(":")
        parts = rest.split()
        if parts and parts[0].isdigit():
            info[key.strip()] = int(parts[0])
    return info


def _read_swaps() -> list[dict]:
    """Active swap devices from /proc/swaps (sizes in kB).

    The kernel escapes spaces and other special characters in the
    device name as octal (e.g. a space is written as \\040).
    """
    swaps: list[dict] = []
    for line in _SWAPS_PATH.read_text().splitlines()[1:]:
        parts = line.split()
        if len(parts) < 5:
            continue
        device = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), parts[0])
        swaps.append({
            "device":   device,
            "size_kb":  int(parts[2]),
            "used_kb":  int(parts[3]),
            "priority": int(parts[4]),
        })
    return swaps


def _swap_fits_in_ram(meminfo: dict[str, int], swaps: list[dict]) -> tuple[bool, int, int]:
    """Whether all used swap can move into RAM and still leave the
    safety margin free. Returns (fits, needed_kb, available_kb)."""
    used = sum(s["used_kb"] for s in swaps)
    margin = max(_MIN_MARGIN_KB, int(meminfo.get("MemTotal", 0) * _MARGIN_FRACTION))
    available = meminfo.get("MemAvailable", 0)
    needed = used + margin
    return available >= needed, needed, available


def _cycle_swap(swaps: list[dict]) -> bool:
    """Turn off exactly the given swap devices, then turn the same ones
    back on with their original priority. Unlike `swapoff -a` /
    `swapon -a`, this also brings back swap that is not listed in
    /etc/fstab (zram, systemd generators)."""
    ok = True
    turned_off: list[dict] = []
    for s in swaps:
        # No time limit: on a slow drive swapoff reads back about 20 MB/s,
        # so a few GB take minutes, and the caller has already checked
        # that the data fits in RAM. Ctrl+C still reaches swapoff.
        if _run(["swapoff", s["device"]], True, timeout=None):
            turned_off.append(s)
        else:
            ok = False
            center_print(f"    {RED}[✗] Could not turn off {s['device']}; leaving it on.{RESET}")
    for s in turned_off:
        # Negative priorities are assigned by the kernel and cannot be
        # passed to swapon, which accepts only 0..32767.
        prio = ["-p", str(s["priority"])] if s["priority"] >= 0 else []
        if not _run(["swapon", *prio, s["device"]], True):
            ok = False
            center_print(f"    {RED}[✗] Could not turn {s['device']} back on. Run: sudo swapon {s['device']}{RESET}")
    return ok


def manage_memory_optimization() -> None:
    clear_screen(); header("Engine Optimization: RAM & Swap Reset")
    if not state.HAS_SUDO_PERM:
        center_print(f"{RED} [✗] Error: This operation requires Sudo privileges.{RESET}")
        wait_for_enter(); return

    center_print(f"{WHITE}{BOLD}[WHAT THIS DOES:]{RESET}")
    center_print(f"  {DIM}●{RESET} Page cache is reclaimable: the kernel frees it by itself when programs need RAM.")
    center_print(f"  {DIM}●{RESET} Dropping it usually makes the system SLOWER for a while, until the cache refills.")
    center_print(f"  {DIM}●{RESET} Cycling swap moves swapped-out data back into RAM, if it fits.")
    center_print(f"  {DIM}●{RESET} Useful for benchmarks or after a memory spike, not as routine cleanup.")
    print(); _divider(); print()

    center_print(f"{CYAN}  [*] Current Memory Snapshot:{RESET}")
    subprocess.run(['free', '-h'])
    print()

    try:
        meminfo = _read_meminfo()
        swaps = _read_swaps()
    except (OSError, ValueError):
        meminfo, swaps = {}, []
        center_print(f"{YELLOW}  [!] Could not read /proc/meminfo or /proc/swaps. Swap will not be touched.{RESET}")

    fits, needed, available = _swap_fits_in_ram(meminfo, swaps)
    used_swap = sum(s["used_kb"] for s in swaps)
    cycle = used_swap > 0 and fits

    center_print(f"{WHITE}{BOLD}[PROCEDURE:]{RESET}")
    center_print(f"  {DIM}1.{RESET} Synchronize filesystem buffers (Safe-Write)")
    center_print(f"  {DIM}2.{RESET} Drop page cache, dentries and inodes")
    if not swaps:
        center_print(f"  {DIM}3. Cycle swap: skipped, no active swap{RESET}")
    elif used_swap == 0:
        center_print(f"  {DIM}3. Cycle swap: skipped, swap is empty, so there is nothing to move back into RAM{RESET}")
    elif not fits:
        center_print(f"  {RED}3. Cycle swap: REFUSED{RESET}")
        center_print(f"     {RED}Needs {format_size(needed * 1024)} of free RAM (used swap + safety margin),"
                     f" only {format_size(available * 1024)} available.{RESET}")
        center_print(f"     {RED}Turning swap off now would make the kernel kill processes.{RESET}")
    else:
        center_print(f"  {DIM}3.{RESET} Cycle swap: {', '.join(s['device'] for s in swaps)}")
    print()

    question = "Initiate memory optimization routine?" if cycle else "Clear the page cache only? Swap will not be touched."
    if ask_yes_no(f"{YELLOW}  [?] {question}{RESET}"):
        center_print(f"\n{CYAN}  [*] Synchronizing buffers...{RESET}")
        _run(['sync'], True)

        center_print(f"{CYAN}  [*] Dropping page cache...{RESET}")
        _run(['sh', '-c', 'echo 3 > /proc/sys/vm/drop_caches'], True)

        if cycle:
            center_print(f"{CYAN}  [*] Cycling swap (moving data back to RAM)...{RESET}")
            center_print(f"{DIM}      This can take several minutes on a slow drive. Please wait.{RESET}")
            _cycle_swap(swaps)

        if state.IS_DRY_RUN:
            center_print(f"\n{GREEN}  [✓] Dry run complete. Nothing was changed.{RESET}")
        else:
            center_print(f"\n{GREEN}  [✓] Done.{'' if cycle else ' Swap was not changed.'}{RESET}")
            center_print(f"{CYAN}  [*] New Memory Snapshot:{RESET}")
            subprocess.run(['free', '-h'])
    else:
        center_print(f"\n{YELLOW}  [-] Optimization aborted.{RESET}")

    wait_for_enter()
