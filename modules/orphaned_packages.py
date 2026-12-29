"""Module [4]: Orphaned Package Discovery."""
import subprocess

from core import state
from core.fs_utils import _apt_env, _run
from ui.colors import CYAN, DIM, GREEN, RED, RESET, YELLOW
from ui.terminal import ask_yes_no, center_print, clear_screen, header, wait_for_enter


def _parse_simulated_removals(out: str) -> list[str]:
    """Package names from the "Remv <pkg>" / "Purg <pkg>" lines of an
    `apt-get -s` run in the C locale. Unlike the "will be REMOVED"
    list, these lines are one package each and carry no "*" marker."""
    return [line.split()[1] for line in out.splitlines()
            if line.startswith(("Remv ", "Purg ")) and len(line.split()) > 1]


def manage_orphaned_packages() -> None:
    clear_screen(); header("Orphaned Package Discovery")
    if not state.HAS_SUDO_PERM:
        center_print(f"{RED}  [✗] Error: Sudo privileges required.{RESET}"); wait_for_enter(); return
    center_print(f"{CYAN}  [*] Querying APT for redundant dependencies...{RESET}\n")
    try:
        # --purge also removes their config files, so they do not stay
        # behind as "rc" (residual-config) packages.
        out = subprocess.check_output(["sudo", "apt-get", "-s", "autoremove", "--purge"], text=True, env=_apt_env())
    except Exception: out = ""
    orphans = _parse_simulated_removals(out)
    if not orphans:
        center_print(f"{GREEN}  [✓] No orphaned packages identified.{RESET}"); wait_for_enter(); return
    center_print(f"{YELLOW}  [!] Identified {len(orphans)} orphaned packages:{RESET}\n")
    for pkg in sorted(orphans): center_print(f"    {DIM}→{RESET}  {pkg}")
    print()

    prompt = "Purge all listed orphaned dependencies?" if not state.IS_DRY_RUN else "Simulate orphaned package purge?"
    if ask_yes_no(f"{YELLOW}  [?] {prompt}{RESET}"):
        print(); center_print(f"{CYAN}  [*] Executing systemic purge...{RESET}")
        if _run(['apt-get', 'autoremove', '--purge', '-y'], True):
            msg = "System free of orphaned artifacts." if not state.IS_DRY_RUN else "Dry run complete. No packages were removed."
            center_print(f"{GREEN}  [✓] Success: {msg}{RESET}")
        else: center_print(f"{RED}  [✗] Failure: Purge routine encountered an error.{RESET}")
    else: print(); center_print(f"{YELLOW}  [-] Aborted: No packages were removed.{RESET}")
    wait_for_enter()
