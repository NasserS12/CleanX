"""Module [1]: User Cache Sweeper."""
import os
from pathlib import Path

from core import state
from core.fs_utils import (
    _find_recursive_targets,
    delete_path_content,
    format_size,
    print_described_table,
    scan_described_paths,
)
from core.sudo import get_user_home
from ui.colors import BOLD, CYAN, DIM, GREEN, RED, RESET, YELLOW
from ui.terminal import (
    ask_selection,
    ask_yes_no,
    center_print,
    clear_screen,
    header,
    wait_for_enter,
)


def _cache_targets(home: Path) -> list[dict]:
    """Cache folders that are wiped together. A snap app's
    XDG_CACHE_HOME is ~/snap/<app>/common/.cache, so a snap browser
    keeps its cache there instead of under ~/.cache. Only the
    browser's own cache folder is listed: the rest of that folder
    (gio-modules, fontconfig, ...) is runtime state the snap's
    launcher manages."""
    return [
        {"label": "Node Package Manager (npm)", "path": str(home / ".npm"), "desc": "Download cache for Javascript development libraries.", "is_important": False},
        {"label": "User Temporary Staging", "path": str(home / "tmp"), "desc": "Personal temporary folder for miscellaneous user data.", "is_important": False},
        {"label": "VS Code Interface Cache", "path": str(home / ".config/Code/Cache"), "desc": "Temporary Electron UI files for Visual Studio Code.", "is_important": False},
        {"label": "VS Code Script Cache", "path": str(home / ".config/Code/CachedData"), "desc": "Compiled script versions for faster VS Code launch.", "is_important": False},
        {"label": "VS Code Extension Cache", "path": str(home / ".vscode/extensions/.cache"), "desc": "Metadata and cached assets for your IDE plugins.", "is_important": False},
        {"label": "Firefox Web Cache", "path": str(home / ".cache/mozilla/firefox"), "desc": "Stored website snapshots and assets from Firefox.", "is_important": False},
        {"label": "Firefox Web Cache (Snap)", "path": str(home / "snap/firefox/common/.cache/mozilla/firefox"), "desc": "Stored website snapshots and assets from the Firefox snap.", "is_important": False},
        {"label": "Chrome Web Cache", "path": str(home / ".cache/google-chrome"), "desc": "Stored website snapshots and assets from Chrome.", "is_important": False},
        {"label": "Brave Web Cache", "path": str(home / ".cache/BraveSoftware/Brave-Browser"), "desc": "Stored website snapshots and assets from Brave.", "is_important": False},
        {"label": "Brave Web Cache (Snap)", "path": str(home / "snap/brave/common/.cache/BraveSoftware/Brave-Browser"), "desc": "Stored website snapshots and assets from the Brave snap.", "is_important": False},
    ]


def _is_broken_link(path: Path) -> bool:
    return path.is_symlink() and not path.exists()


def _print_dead_links(links: list[Path], home: Path) -> None:
    """Number each broken link and show where it points. They are never
    part of the cache wipe: a dangling link can be intentional (a
    project's build output, a Wine prefix drive that is not mounted)."""
    center_print(f"{BOLD}{YELLOW}Broken Symlinks in Home Folder (only the ones you choose){RESET}")
    center_print(f"{DIM}Links whose target is missing. Deleting one removes only the link.{RESET}")
    print()
    for i, link in enumerate(links, 1):
        try:
            target = os.readlink(link)
        except OSError:
            target = "?"
        shown = f"~/{link.relative_to(home)}" if link.is_relative_to(home) else str(link)
        print(f"    {i:>3}.  {shown}")
        print(f"          {DIM}→ {target}{RESET}")
    print()


def manage_user_cache() -> None:
    clear_screen(); header("User Cache Sweeper")
    home = get_user_home()
    targets = _cache_targets(home)
    # Personal data, not cache: never part of the cache wipe, each one
    # is offered separately and defaults to No.
    opt_in_targets = [
        {"label": "Command History (~/.bash_history)", "path": str(home / ".bash_history"), "desc": "Your terminal command history. Not cache: it cannot be rebuilt.", "is_important": True},
        {"label": "Trash (~/.local/share/Trash)", "path": str(home / ".local/share/Trash"), "desc": "Files you deleted but can still restore. Emptying it is permanent.", "is_important": True},
    ]
    center_print(f"{CYAN}  [*] Initiating comprehensive user profile scan...{RESET}\n")
    results = scan_described_paths(targets)
    opt_in = [r for r in scan_described_paths(opt_in_targets) if r["exists"]]
    pyc_paths, pyc_size = _find_recursive_targets(home, "__pycache__")
    results.append({"label": "Python Bytecode Junk", "path": pyc_paths, "desc": "Recursive __pycache__ clusters found in your project folders.", "is_important": False, "exists": bool(pyc_paths), "size_bytes": pyc_size, "size_fmt": format_size(pyc_size), "is_list": True})
    # snapd manages the links under ~/snap (<app>/current -> revision,
    # <rev>/.themes -> /snap/<app>/<rev>/...); they only resolve inside
    # the snap, so they look broken from here but are not junk.
    snap_dir = home / "snap"
    dead_links = sorted(p for p in _find_recursive_targets(home, "broken_symlinks")[0] if not p.is_relative_to(snap_dir))
    total = print_described_table(results, title=f"Target Profile: {CYAN}{home}{RESET}")
    has_cache = total > 0
    if opt_in:
        print_described_table(opt_in, title=f"{YELLOW}Personal data (not cache, only if you choose it){RESET}")
    if dead_links:
        _print_dead_links(dead_links, home)
    if not has_cache and not opt_in and not dead_links:
        center_print(f"{GREEN}  [✓] Clean: No cache clutter detected.{RESET}"); wait_for_enter(); return

    if state.IS_DRY_RUN:
        center_print(f"{YELLOW}  [i] DRY RUN ACTIVE. No files will be deleted — simulation only.{RESET}")
    else:
        center_print(f"{RED}  [!] WARNING: PURGE IS PERMANENT. Files will NOT go to Trash.{RESET}")

    chosen: list[dict] = []
    if has_cache:
        prompt = "Wipe all listed profile caches?" if not state.IS_DRY_RUN else "Simulate profile cache wipe?"
        if ask_yes_no(f"{YELLOW}  [?] {prompt}{RESET}"):
            chosen += [r for r in results if r["exists"]]
    for r in opt_in:
        verb = "Delete" if not state.IS_DRY_RUN else "Simulate deleting"
        if ask_yes_no(f"{YELLOW}  [?] {verb} {r['label']} ({r['size_fmt']})?{RESET}", default_no=True):
            chosen.append(r)
    if dead_links:
        verb = "Delete" if not state.IS_DRY_RUN else "Simulate deleting"
        picked = ask_selection(f"{YELLOW}  [?] {verb} which broken symlinks?{RESET}", len(dead_links))
        links = [dead_links[i] for i in picked]
        kept = [p for p in links if not _is_broken_link(p)]
        if kept:
            center_print(f"{DIM}       {len(kept)} link(s) kept: no longer broken or gone since the scan.{RESET}")
        links = [p for p in links if p not in kept]
        if links:
            chosen.append({"label": f"Broken Symlinks in Home Folder ({len(links)} chosen)", "path": links, "is_list": True})

    if chosen:
        print(); center_print(f"{CYAN}  [*] {'Erasing' if not state.IS_DRY_RUN else 'Simulating erasure of'} files...{RESET}")
        for r in chosen:
            paths = r["path"] if r.get("is_list") else [r["path"]]
            for t in paths: delete_path_content(Path(t), delete_root=r.get("is_list", False))
            center_print(f"    [{GREEN}✓{RESET}]  {r['label']}")
        msg = "User profile scrubbed successfully." if not state.IS_DRY_RUN else "Dry run complete. No files were removed."
        print(); center_print(f"{GREEN}  [✓] Done: {msg}{RESET}")
    else: print(); center_print(f"{YELLOW}  [-] Aborted: No data was removed.{RESET}")
    wait_for_enter()
