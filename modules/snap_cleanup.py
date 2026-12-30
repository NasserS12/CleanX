"""Module [3]: Snap Version Scrubber."""
import re
import subprocess

from core import state
from core.fs_utils import _run
from ui.colors import CYAN, DIM, GREEN, RED, RESET, YELLOW
from ui.terminal import ask_yes_no, center_print, clear_screen, header, wait_for_enter

# A revision is a number, or x<number> for a snap installed from a
# local file.
_REV_RE = re.compile(r"x?\d+")


def _parse_disabled_revisions(out: str) -> list[tuple[str, str]]:
    """(name, revision) for each disabled revision in `snap list --all`.
    Columns are Name, Version, Rev, Tracking, Publisher, Notes; no cell
    holds spaces (empty ones print "-"), so the revision is the 3rd
    field and Notes the last. Only Notes decides: a snap called
    "disabled-dock" or a version "2.0-disabled" is not disabled."""
    found = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) < 6:
            continue
        name, rev, notes = parts[0], parts[2], parts[-1]
        if _REV_RE.fullmatch(rev) and "disabled" in notes.split(","):
            found.append((name, rev))
    return found


def clean_snap_old_versions() -> None:
    clear_screen(); header("Snap Version Scrubber")
    if not state.HAS_SUDO_PERM:
        center_print(f"{RED}  [✗] Error: Sudo privileges required.{RESET}"); wait_for_enter(); return
    center_print(f"{CYAN}  [*] Searching for disabled Snap revisions...{RESET}\n")
    try: out = subprocess.check_output(["snap", "list", "--all"], text=True)
    except Exception: out = ""
    disabled = _parse_disabled_revisions(out)
    if not disabled:
        center_print(f"{GREEN}  [✓] No old Snap revisions found.{RESET}"); wait_for_enter(); return
    for name, rev in disabled: center_print(f"  {DIM}→{RESET}  {name:<28}  {DIM}[rev: {rev}]{RESET}")
    print()
    center_print(f"{DIM}  The current versions stay. You will not be able to go back to these old versions with \"snap revert\".{RESET}")

    prompt = "Permanently remove these disabled revisions?" if not state.IS_DRY_RUN else "Simulate Snap revision removal?"
    if ask_yes_no(f"{YELLOW}  [?] {prompt}{RESET}"):
        print(); center_print(f"{CYAN}  [*] {'Removing' if not state.IS_DRY_RUN else 'Simulating removal of'} revisions...{RESET}\n")
        for n, r in disabled:
            ok = _run(['snap', 'remove', n, f'--revision={r}'], True)
            status = f"{GREEN}✓" if ok else f"{RED}✗"
            center_print(f"    [{status}{RESET}]  {n} (rev {r})")
        msg = "Old revisions removed." if not state.IS_DRY_RUN else "Dry run complete. No Snaps were modified."
        print(); center_print(f"{GREEN}  [✓] Done: {msg}{RESET}")
    else: print(); center_print(f"{YELLOW}  [-] Aborted: No revisions were removed.{RESET}")
    wait_for_enter()
