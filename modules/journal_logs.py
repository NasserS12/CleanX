"""Module [6]: Journalctl Log Vacuum."""
import re
import subprocess
import time

from core import state
from core.fs_utils import _run
from ui.colors import BOLD, CYAN, DIM, GREEN, RED, RESET, WHITE, YELLOW
from ui.terminal import (
    _divider,
    ask_choice,
    ask_yes_no,
    center_print,
    clear_screen,
    cols,
    header,
    wait_for_enter,
)

# Logs are evidence when troubleshooting or investigating a break-in,
# so the default keeps two weeks.
_DEFAULT_TIME = "2weeks"
_DEFAULT_SIZE = "500M"

# journalctl reads a bare number as seconds ("2" keeps 2 seconds of
# logs), "m" as minutes but "M" as months, and 0 as "no limit", so a
# unit is required, the single letters m/M and seconds are refused,
# and the value must be above zero.
_TIME_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(min|minutes?|h|hr|hours?|d|days?|w|weeks?|months?|y|years?)",
    re.IGNORECASE,
)
# journalctl takes K, M, G, T (base 1024) and reads a bare number as
# bytes; "MB"/"MiB" and lowercase are accepted here and passed on as
# the single uppercase letter it understands.
_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([KMGT])(?:i?B)?", re.IGNORECASE)


def _parse_time_limit(raw: str) -> str | None:
    m = _TIME_RE.fullmatch(raw.strip())
    if not m or float(m.group(1)) <= 0:
        return None
    return f"{m.group(1)}{m.group(2).lower()}"


def _parse_size_limit(raw: str) -> str | None:
    m = _SIZE_RE.fullmatch(raw.strip())
    if not m or float(m.group(1)) <= 0:
        return None
    return f"{m.group(1)}{m.group(2).upper()}"


def _time_error(raw: str) -> str:
    """Why a time limit was refused. "m" alone gets its own reason:
    journalctl reads 1m as 1 minute and 1M as 1 month."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*m", raw.strip(), re.IGNORECASE)
    if m:
        n = m.group(1)
        return f'"m" is unclear: type {n}min or {n}month.'
    return "Use a number and a unit: min, h, days, weeks, months, years (e.g., 10days)."


def _ask_limit(question: str, default: str, parse, error) -> str | None:
    """Ask until the answer parses; Enter gives `default`. Returns None
    on Ctrl+C or end of input."""
    while True:
        center_print(f"{YELLOW}  [?] {question} [default: {default}]:{RESET}")
        try:
            raw = input(" " * max(0, cols() // 2 - 3) + "  ➜  ")
        except (KeyboardInterrupt, EOFError):
            print()
            return None
        if not raw.strip():
            return default
        value = parse(raw)
        if value is not None:
            return value
        center_print(f"{RED}  [!] {error(raw) if callable(error) else error}{RESET}")
        time.sleep(1.2)


def manage_journal_logs() -> None:
    clear_screen(); header("Journalctl Log Vacuum")
    if not state.HAS_SUDO_PERM:
        center_print(f"{RED}  [✗] Error: Sudo privileges required.{RESET}"); wait_for_enter(); return

    center_print(f"{CYAN}  [*] Calculating current journal size...{RESET}")
    try:
        out = subprocess.check_output(["sudo", "journalctl", "--disk-usage"], text=True)
        center_print(f"  {YELLOW}{out.strip()}{RESET}")
    except Exception: pass
    print()

    center_print(f"{WHITE}{BOLD}[HOW IT WORKS:]{RESET}")
    center_print(f"  {DIM}●{RESET} {BOLD}Vacuum by Time:{RESET} Keeps recent logs and erases the old ones.")
    center_print(f"    {DIM}(Example: '2weeks', the default, keeps the last 14 days of history){RESET}")
    center_print(f"  {DIM}●{RESET} {BOLD}Vacuum by Size:{RESET} Sets a maximum 'budget' for log files.")
    center_print(f"    {DIM}(Example: '200M' deletes logs until only 200MB remains){RESET}")
    print(); _divider(); print()

    center_print(f"  {GREEN}{BOLD}[1]{RESET}  Vacuum by Time")
    center_print(f"  {GREEN}{BOLD}[2]{RESET}  Vacuum by Size")
    center_print(f"  {RED}{BOLD}[0]{RESET}  Cancel")
    print()

    choice = ask_choice(["0", "1", "2"])
    if choice == "0": return

    if choice == "1":
        center_print(f"{DIM}  Default {_DEFAULT_TIME}: logs are evidence when troubleshooting or investigating a break-in.{RESET}")
        limit = _ask_limit("Keep how much history? (e.g., 2weeks, 10days, 1month)", _DEFAULT_TIME, _parse_time_limit,
                           _time_error)
        if limit is None: return
        cmd = ["journalctl", f"--vacuum-time={limit}"]
    else:
        limit = _ask_limit("Enter size limit (e.g., 500M, 1G)", _DEFAULT_SIZE, _parse_size_limit,
                           "Use a number and K, M, G or T (e.g., 500M).")
        if limit is None: return
        cmd = ["journalctl", f"--vacuum-size={limit}"]

    if state.IS_DRY_RUN:
        center_print(f"{YELLOW}  [i] DRY RUN ACTIVE. No log entries will be deleted — simulation only.{RESET}")
    else:
        center_print(f"{RED}  [!] WARNING: PURGE IS PERMANENT. Log entries will be lost.{RESET}")

    prompt = f"Execute vacuum with limit '{limit}'?" if not state.IS_DRY_RUN else "Simulate journal vacuum?"
    if ask_yes_no(f"{YELLOW}  [?] {prompt}{RESET}"):
        print(); center_print(f"{CYAN}  [*] {'Vacuuming' if not state.IS_DRY_RUN else 'Simulating vacuum of'} journal logs...{RESET}")
        if _run(cmd, True):
            msg = "Journal logs vacuumed successfully." if not state.IS_DRY_RUN else "Dry run complete. No logs were removed."
            center_print(f"{GREEN}  [✓] Success: {msg}{RESET}")
        else:
            center_print(f"{RED}  [✗] Failure: Vacuum routine encountered an error.{RESET}")
    else: print(); center_print(f"{YELLOW}  [-] Aborted: Logs preserved.{RESET}")
    wait_for_enter()
