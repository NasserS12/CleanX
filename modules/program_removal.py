"""Module [7]: Program Deep Removal & Residual Purge.

Detects the package manager (APT/Snap/Flatpak), checks reverse
dependencies against a critical-package blacklist, finds residual
config/cache/data files, and removes both — safely.
"""
import re
import subprocess
import time
from pathlib import Path

from core import state
from core.fs_utils import (
    _apt_env,
    _is_protected_home_path,
    _is_protected_path,
    _parse_simulated_installs,
    _parse_simulated_removals,
    _run,
    _walk_size,
    delete_path_content,
    format_size,
)
from core.sudo import get_user_home
from ui.colors import BOLD, CYAN, DIM, GREEN, RED, RESET, YELLOW
from ui.terminal import (
    _divider,
    ask_choice,
    ask_selection,
    ask_yes_no,
    center_print,
    clear_screen,
    cols,
    header,
    wait_for_enter,
)

# Exact package names (":arch" is ignored). Packages that merely start
# with one of these names (python3-pip, bash-completion, dbus-x11) are
# not critical. A package whose removal would also pull out one of
# these is still blocked: the APT simulation lists every package that
# would go, and each one is checked here.
_CRITICAL_PACKAGES: set[str] = {
    "linux-base", "grub", "grub2", "grub2-common", "shim",
    "systemd", "systemd-sysv", "systemd-boot", "systemd-boot-efi",
    "systemd-cryptsetup", "systemd-resolved",
    "initramfs-tools", "initramfs-tools-core", "initramfs-tools-bin",
    "dracut", "dracut-core", "dracut-install",
    "init", "udev", "dbus", "libc6", "libc-bin", "apt", "dpkg",
    "bash", "coreutils", "util-linux", "mount", "sudo", "passwd",
    "sudo-rs",  # provides sudo on newer Ubuntu (checked on 26.04)
    "login", "adduser", "base-files", "base-passwd", "sysvinit-utils",
    "python3", "python3-minimal", "network-manager",
    "ifupdown", "iproute2", "openssh-server", "openssh-client",
    "gnome-shell", "ubuntu-minimal", "ubuntu-desktop",
    "ubuntu-desktop-minimal", "xorg", "xserver-xorg",
    # Purging the snapd deb deletes every snap and /var/lib/snapd.
    "snapd", "flatpak",
    # Login screens, graphical admin prompts, HTTPS certificates.
    "gdm3", "lightdm", "sddm", "polkitd", "policykit-1", "ca-certificates",
    # Unlock an encrypted or LVM root filesystem at boot.
    "cryptsetup", "cryptsetup-initramfs", "lvm2",
    # Kernel metapackages: they pull in every new kernel. Their
    # "-hwe-", "-edge" ... variants are in _CRITICAL_PREFIXES.
    "linux-generic", "linux-virtual", "linux-lowlatency", "linux-aws",
    "linux-azure", "linux-gcp", "linux-oracle", "linux-ibm", "linux-kvm",
    "linux-nvidia", "linux-realtime", "linux-raspi",
    # Headers metapackages, by exact name. Headers of one kernel version
    # (linux-headers-7.0.0-31-generic) are safe to remove; those of the
    # running kernel and the "-hwe-" variants are caught by the APT
    # simulation, which would also take the kernel metapackage.
    "linux-headers-generic", "linux-headers-virtual", "linux-headers-lowlatency",
    "linux-headers-aws", "linux-headers-azure", "linux-headers-azure-fde",
    "linux-headers-gcp", "linux-headers-gke", "linux-headers-ibm", "linux-headers-kvm",
    "linux-headers-nvidia", "linux-headers-nvidia-bos", "linux-headers-oracle",
    "linux-headers-raspi", "linux-headers-realtime", "linux-headers-vmware",
    # Server metapackages.
    "ubuntu-server", "ubuntu-server-minimal", "ubuntu-standard",
    # Desktop metapackages of the Ubuntu flavours.
    "kubuntu-desktop", "xubuntu-desktop", "xubuntu-desktop-minimal", "xubuntu-core",
    "lubuntu-desktop", "lubuntu-desktop-minimal", "ubuntu-mate-desktop", "ubuntu-mate-core",
    "ubuntu-budgie-desktop", "ubuntu-budgie-desktop-minimal", "ubuntustudio-desktop",
    "ubuntustudio-desktop-core", "ubuntukylin-desktop", "ubuntu-unity-desktop",
    "edubuntu-desktop", "edubuntu-desktop-minimal", "ubuntucinnamon-desktop",
    "ubuntucinnamon-desktop-minimal",
}

# Families where every member is critical: kernels, their modules and
# signed images (any version or flavour), the variants of
# the kernel metapackages, and the GRUB and shim bootloader packages.
# Each entry ends with "-" so it cannot match an unrelated name.
_CRITICAL_PREFIXES: tuple[str, ...] = (
    "linux-image-", "linux-modules-", "linux-signed-",
    "linux-generic-", "linux-virtual-", "linux-lowlatency-", "linux-oem-",
    "linux-hwe-", "linux-aws-", "linux-azure-", "linux-gcp-", "linux-oracle-",
    "linux-ibm-", "linux-kvm-", "linux-nvidia-", "linux-realtime-", "linux-raspi-",
    "grub-", "shim-",
)

# Extra folder names (relative to ~/.config, ~/.local/share, ~/.cache
# and ~ as a hidden dir) for programs whose data folder differs from
# the package name. Never list a vendor folder shared by several
# programs (~/.config/Google also holds Android Studio; ~/.mozilla holds
# the Firefox profile next to folders such as native-messaging-hosts
# that other Mozilla apps use): point at the program's own subfolder
# instead, e.g. "mozilla/firefox" (~/.mozilla/firefox, and the XDG
# location ~/.config/mozilla/firefox).
_PKG_ALIASES: dict[str, list[str]] = {
    # Keys are real package names (APT, Snap). The package name itself
    # and, for "-stable" packages, the name without "-stable"
    # (google-chrome-stable -> google-chrome) are always searched, so
    # only folders that differ from those are listed here.
    "brave":                 ["BraveSoftware/Brave-Browser"],   # snap
    "brave-browser":         ["BraveSoftware/Brave-Browser"],
    "brave-browser-beta":    ["BraveSoftware/Brave-Browser-Beta"],
    "brave-browser-nightly": ["BraveSoftware/Brave-Browser-Nightly"],
    "chromium-browser":      ["chromium"],                      # Ubuntu
    "firefox":               ["mozilla/firefox"],
    "thunderbird":           ["Thunderbird"],
    "gimp":                  ["GIMP"],
    "libreoffice":           ["LibreOffice"],
    "code":                  ["Code", "vscode"],
    "vscode":                ["Code", "vscode"],
    "code-insiders":         ["Code - Insiders", "vscode-insiders"],
    "discord":               ["Discord"],
    "zoom":                  ["Zoom"],
    "obs-studio":            ["obs"],
    "steam":                 ["steam", "Steam"],
    "steam-launcher":        ["steam", "Steam"],                # Valve's deb
    "steam-installer":       ["steam", "Steam"],                # Ubuntu
    "skype":                 ["skypeforlinux", "Skype"],        # snap
    "skypeforlinux":         ["skypeforlinux", "Skype"],
}


# How each package manager is shown to the user. "apt-rc" is an APT
# package that was removed but whose system config files are still
# there (dpkg status "rc").
_PM_LABELS: dict[str, str] = {
    "apt":     "APT",
    "apt-rc":  "APT, removed, config files left",
    "snap":    "SNAP",
    "flatpak": "FLATPAK",
}


def _is_critical_package(name: str) -> bool:
    name = name.split(":")[0]  # libc6:i386 is as critical as libc6
    return name in _CRITICAL_PACKAGES or name.startswith(_CRITICAL_PREFIXES)


# Snaps that other snaps are built on: snapd itself, the base snaps
# (core, core18 ... core26: "core" and digits only, so corectrl is not
# one; bare) and the content snaps that supply GNOME, Mesa and the
# themes. Removing one breaks every snap using it.
# Snap side only: an APT package such as gnome-calculator is not one.
_CRITICAL_SNAPS: set[str] = {"snapd", "bare", "gtk-common-themes"}
_CRITICAL_SNAP_PREFIXES: tuple[str, ...] = ("gnome-", "mesa-")
_BASE_SNAP = re.compile(r"core\d*")


def _is_critical_snap(name: str) -> bool:
    return (name in _CRITICAL_SNAPS or name.startswith(_CRITICAL_SNAP_PREFIXES)
            or _BASE_SNAP.fullmatch(name) is not None)


def _simulate_apt_purge(pkg: str, autoremove: bool) -> tuple[list[str], list[str]] | None:
    """Ask APT, without changing anything, what purging `pkg` would do.
    Returns (packages removed, packages installed), or None if the
    simulation failed. Read-only, so it also runs in Dry Run."""
    cmd = ["apt-get", "-s", "purge", *(["--autoremove"] if autoremove else []), pkg]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=_apt_env())
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    return _parse_simulated_removals(r.stdout), _parse_simulated_installs(r.stdout)


def _get_apt_reverse_deps(pkg: str) -> list[str]:
    """Installed packages that Depend or Pre-Depend on `pkg`. Without
    the --no-* flags apt-cache also lists packages that only recommend,
    suggest, enhance, conflict with, break or replace it (for example
    ubuntu-desktop-minimal only Recommends firefox). Shown as a warning
    only: whether a dependent would really go is decided by the APT
    simulation, since a dependency can also be met by an alternative."""
    try:
        r = subprocess.run(
            ["apt-cache", "rdepends", "--installed", "--no-recommends", "--no-suggests",
             "--no-enhances", "--no-conflicts", "--no-breaks", "--no-replaces", pkg],
            capture_output=True, text=True, timeout=15, env=_apt_env(),
        )
        deps: list[str] = []
        capture = False
        for line in r.stdout.splitlines():
            if line.strip() == "Reverse Depends:":
                capture = True
                continue
            if capture:
                dep = line.strip().lstrip("|").strip()
                if dep:
                    deps.append(dep)
        return list(set(deps))
    except Exception:
        return []


def _program_key(name: str, pm: str | None) -> str:
    """Name used to tell that two packages are copies of one program:
    the last part of a Flatpak ID (org.mozilla.firefox -> firefox), else
    the package name without "-stable" and ":arch"."""
    if pm == "flatpak" and "." in name:
        return name.split(".")[-1].lower()
    return name.split(":")[0].removesuffix("-stable").lower()


_PM_QUERY_NAMES = {"apt": "dpkg-query", "snap": "snap list", "flatpak": "flatpak list"}
_PM_PLURALS = {"apt": "APT packages", "snap": "snaps", "flatpak": "Flatpak apps"}


def _installed_copies() -> dict[str, set[str]]:
    """Installed APT packages, snaps and Flatpak apps. Read-only.
    "failed" holds each package manager whose query failed (error
    status, timeout): what it has installed is unknown, so folders that
    could belong to it must be kept. A command that is not there at all
    means nothing is installed with it."""
    copies: dict[str, set[str]] = {"apt": set(), "snap": set(), "flatpak": set(), "failed": set()}
    queries = [
        ("apt", ["dpkg-query", "-W", "-f=${db:Status-Abbrev} ${binary:Package}\n"]),
        ("snap", ["snap", "list"]),
        ("flatpak", ["flatpak", "list", "--app", "--columns=application"]),
    ]
    for pm, cmd in queries:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        except FileNotFoundError:
            continue  # not installed: nothing installed with it
        except Exception:
            copies["failed"].add(pm)
            continue
        if r.returncode != 0:
            copies["failed"].add(pm)
            continue
        lines = r.stdout.splitlines()
        if pm == "snap":
            # "Name Version Rev ..." header; no header means no snaps.
            lines = lines[1:] if lines and lines[0].startswith("Name") else []
        for line in lines:
            parts = line.split()
            if pm == "apt":
                if len(parts) == 2 and parts[0][1:2] == "i":
                    copies["apt"].add(parts[1].split(":")[0])
            elif parts:
                copies[pm].add(parts[0])
    return copies


def _owned_by_other_copy(path: Path, pkg: str, pm: str | None,
                         installed: dict[str, set[str]] | None, home: Path) -> str | None:
    """Why `path` must be kept because another installed copy still uses
    it ("snap firefox is still installed"), or None."""
    if not installed:
        return None
    try:
        rel = path.relative_to(home).parts
    except ValueError:
        rel = ()
    failed = installed.get("failed", set())

    def unknown(other_pm: str) -> str:
        return f"could not check installed {_PM_PLURALS[other_pm]}"

    if len(rel) >= 2 and rel[0] == "snap":
        name = rel[1]
        if pm == "snap" and name == pkg:
            return None
        if "snap" in failed:
            return unknown("snap")
        if name in installed.get("snap", set()):
            return f"snap {name} is still installed"
        return None
    if len(rel) >= 3 and rel[:2] == (".var", "app"):
        app = rel[2]
        if pm == "flatpak" and app == pkg:
            return None
        if "flatpak" in failed:
            return unknown("flatpak")
        if app in installed.get("flatpak", set()):
            return f"Flatpak {app} is still installed"
        return None
    # Shared folders: an unknown package manager may hold another copy.
    # The one doing the removal does not count: the copy it holds under
    # this name is the one being removed.
    removing = {"apt-rc": "apt"}.get(pm, pm)
    for other_pm in ("apt", "snap", "flatpak"):
        if other_pm in failed and other_pm != removing:
            return unknown(other_pm)
    key = _program_key(pkg, pm)
    for other_pm, label in (("apt", "APT"), ("snap", "snap"), ("flatpak", "Flatpak")):
        for name in sorted(installed.get(other_pm, set())):
            if name == pkg and other_pm == {"apt-rc": "apt"}.get(pm, pm):
                continue
            if _program_key(name, other_pm) == key:
                return f"{label} {name} is still installed and may use it"
    return None


_PROTECTED_REASON = "protected, never deleted"


def _collect_residuals(pkg: str, pm: str | None = None,
                       installed: dict[str, set[str]] | None = None,
                       kept: list[tuple[Path, str]] | None = None) -> list[dict]:
    """
    Builds a list of residual paths associated with `pkg`.
    Checks standard XDG dirs, Snap user data and known aliases. A folder
    matches only by its whole name, case ignored (~/.config/VLC for
    "vlc"), never by a longer name that contains it (claude-code is not
    code). Protected folders (~/.config itself, ~/.ssh, ...) are never
    offered; they are added to `kept`.

    For Flatpak: pkg is the full App ID (e.g. com.mitchellh.micro).
    The primary sandbox data lives at ~/.var/app/<AppID>/ and contains
    all user config/cache/data. We also derive the short name from the
    last dotted segment to search common XDG dirs.

    `installed` ({"apt": names, "snap": names, "flatpak": app IDs}, from
    _installed_copies()) is what is still installed. A folder that
    belongs to another installed copy is never offered: ~/snap/<name>
    while that snap is installed, ~/.var/app/<id> while that Flatpak is
    installed, and the shared folders (~/.config, ~/.<name>, ...) while
    any other copy of the same program is installed, since classic
    snaps use them like the deb does. Each folder left out is added to
    `kept` with the reason. None means nothing else is installed.
    """
    home = get_user_home()

    if pm == "flatpak" and "." in pkg:
        short_name = pkg.split(".")[-1]
        search_names: list[str] = list(dict.fromkeys(
            [pkg, short_name]
            + _PKG_ALIASES.get(short_name, [])
            + _PKG_ALIASES.get(pkg, [])
        ))
    else:
        short_name = pkg.removesuffix("-stable")
        search_names = list(dict.fromkeys(
            [pkg, short_name]
            + _PKG_ALIASES.get(pkg, [])
            + _PKG_ALIASES.get(short_name, [])
        ))

    raw_candidates: list[tuple[Path, str]] = []

    if pm == "flatpak":
        flatpak_var = home / ".var" / "app" / pkg
        raw_candidates.append((flatpak_var, f"Flatpak user data (~/.var/app/{pkg})"))

    for name in search_names:
        raw_candidates += [
            (home / ".config"      / name,  f"User config (~/.config/{name})"),
            (home / ".local/share" / name,  f"User data (~/.local/share/{name})"),
            (home / ".cache"       / name,  f"User cache (~/.cache/{name})"),
            (home / f".{name}",             f"Hidden home dir (~/.{name})"),
            (home / f".{name}rc",           f"RC dotfile (~/.{name}rc)"),
        ]

    raw_candidates.append((home / "snap" / pkg, f"Snap user data (~/snap/{pkg})"))

    # The same names with any case: ~/.config/VLC, ~/.Vlc, ~/.VLCrc.
    wanted = {n.lower() for n in search_names if "/" not in n}
    for base, label_prefix, short_base, forms in [
        (home / ".config",      "User config",     "~/.config",      lambda n: {n}),
        (home / ".local/share", "User data",       "~/.local/share", lambda n: {n}),
        (home / ".cache",       "User cache",      "~/.cache",       lambda n: {n}),
        (home,                  "Hidden home dir", "~",              lambda n: {f".{n}", f".{n}rc"}),
    ]:
        names = set().union(*(forms(n) for n in wanted)) if wanted else set()
        try:
            children = list(base.iterdir()) if base.is_dir() else []
        except OSError:
            children = []
        for child in children:
            if child.name.lower() in names and not any(p == child for p, _ in raw_candidates):
                raw_candidates.append((child, f"{label_prefix} ({short_base}/{child.name})"))

    seen: set[Path] = set()
    residuals: list[dict] = []
    for path, label in raw_candidates:
        try:
            resolved = path.resolve()
        except Exception:
            resolved = path
        if resolved in seen:
            continue
        seen.add(resolved)
        if not path.exists():
            continue
        if _is_protected_home_path(path) or (not path.is_symlink() and _is_protected_path(path)):
            if kept is not None:
                kept.append((path, _PROTECTED_REASON))
            continue
        reason = _owned_by_other_copy(path, pkg, pm, installed, home)
        if reason:
            if kept is not None:
                kept.append((path, reason))
            continue
        size = _walk_size(path)
        residuals.append({
            "path":       path,
            "label":      label,
            "size_bytes": size,
            "size_fmt":   format_size(size),
            "exists":     True,
        })
    return residuals


def _search_packages(query: str) -> list[tuple[str, str]]:
    """Search all package managers for packages whose name starts with
    *query*: installed ones, and APT packages removed with their config
    files left ("apt-rc"). Returns a sorted list of (pm, package_name)."""
    results: list[tuple[str, str]] = []
    q = query.lower()

    try:
        # db:Status-Abbrev is not translated, so this needs no locale fix.
        # The 2nd letter is the state: "i" installed, "c" only config
        # files left (removed, not purged). Other states are skipped.
        r = subprocess.run(
            ["dpkg-query", "-W", "-f=${db:Status-Abbrev} ${binary:Package}\n"],
            capture_output=True, text=True, timeout=15
        )
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) != 2 or len(parts[0]) < 2 or not parts[1].lower().startswith(q):
                continue
            if parts[0][1] == "i":
                results.append(("apt", parts[1]))
            elif parts[0][1] == "c":
                results.append(("apt-rc", parts[1]))
    except Exception:
        pass

    try:
        r = subprocess.run(
            ["snap", "list"],
            capture_output=True, text=True, timeout=15
        )
        for line in r.stdout.splitlines()[1:]:
            name = line.split()[0] if line.split() else ""
            if name and name.lower().startswith(q):
                results.append(("snap", name))
    except Exception:
        pass

    try:
        r = subprocess.run(
            ["flatpak", "list", "--app", "--columns=application"],
            capture_output=True, text=True, timeout=15
        )
        for line in r.stdout.splitlines():
            app = line.strip()
            if app:
                short_name = app.split('.')[-1].lower()
                if app.lower().startswith(q) or short_name.startswith(q):
                    results.append(("flatpak", app))
    except Exception:
        pass

    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for pm, name in results:
        key = f"{pm}:{name}"
        if key not in seen:
            seen.add(key)
            unique.append((pm, name))
    return sorted(unique, key=lambda x: (x[1].lower(), x[0]))


def _snap_restore_hint(pkg: str) -> None:
    """How to get a removed snap's data back from its snapshot."""
    center_print(f"{DIM}      To get the data back: install the snap again, find the set ID with{RESET}")
    center_print(f"{DIM}      snap saved {pkg}   then run   sudo snap restore <set-id> {pkg}{RESET}")


def _pick_and_delete_residuals(residuals: list[dict]) -> None:
    """Ask which of the numbered leftovers to delete, show the chosen
    paths in full with their count and total, then confirm (No by
    default). Each one goes through delete_path_content()."""
    verb = "Delete" if not state.IS_DRY_RUN else "Simulate deleting"
    picked = ask_selection(f"{YELLOW}  [?] {verb} which of the {len(residuals)} leftovers above?{RESET}", len(residuals))
    chosen = [residuals[i] for i in picked]
    if not chosen:
        print()
        center_print(f"{YELLOW}  [-] Residual files preserved.{RESET}")
        return
    total = sum(r["size_bytes"] for r in chosen)
    print()
    center_print(f"{YELLOW}  [!] {len(chosen)} chosen, {format_size(total)} in total:{RESET}")
    for r in chosen:
        center_print(f"      {DIM}→{RESET}  {r['path']}  {YELLOW}{r['size_fmt']}{RESET}")
    n = "this 1 item" if len(chosen) == 1 else f"these {len(chosen)} items"
    if state.IS_DRY_RUN:
        question = f"Simulate deleting {n}?"
    else:
        question = f"Delete {n} for good?"
    if not ask_yes_no(f"{RED}  [?] {question}{RESET}", default_no=True):
        print()
        center_print(f"{YELLOW}  [-] Residual files preserved.{RESET}")
        return
    print()
    center_print(f"{CYAN}  [*] {'Purging' if not state.IS_DRY_RUN else 'Simulating purge of'} residual files...{RESET}\n")
    all_ok = True
    for r in chosen:
        ok = delete_path_content(r["path"], delete_root=True)
        all_ok &= ok
        status = f"{GREEN}✓" if ok else f"{RED}✗"
        center_print(f"    [{status}{RESET}]  {r['label']}")
    print()
    if state.IS_DRY_RUN:
        center_print(f"{GREEN}  [✓] Dry run complete. No residuals were removed.{RESET}")
    elif all_ok:
        center_print(f"{GREEN}  [✓] Residuals purged.{RESET}")
    else:
        center_print(f"{RED}  [✗] Some residuals could not be deleted (marked ✗ above).{RESET}")


def remove_program_and_residuals() -> None:
    """
    Interactive deep-removal tool.
    Detects the package manager, checks reverse dependencies, lists residuals,
    then removes both the program and its leftover files — safely.
    """
    clear_screen()
    header("Program Deep Removal & Residual Purge")

    if not state.HAS_SUDO_PERM:
        center_print(f"{RED}  [✗] Error: Sudo privileges are required for this operation.{RESET}")
        wait_for_enter()
        return

    while True:
        clear_screen(); header("Program Deep Removal & Residual Purge")
        center_print(f"{YELLOW}  [?] Enter the program name (or partial name) to remove (or press Enter to cancel):{RESET}")
        c = cols()
        try:
            raw = input(" " * max(0, c // 2 - 3) + "  ➜  ").strip().lower()
        except (KeyboardInterrupt, EOFError):
            print()
            return
        if not raw:
            center_print(f"{YELLOW}  [-] Cancelled.{RESET}")
            wait_for_enter()
            return

        if not re.match(r'^[a-z0-9][a-z0-9+\-._]*$', raw):
            center_print(f"{RED}  [✗] Invalid input: '{raw}'. Aborting.{RESET}")
            time.sleep(2)
            continue

        if len(raw) < 3:
            center_print(f"{RED}  [✗] Please type at least 3 characters.{RESET}")
            time.sleep(2)
            continue

        candidates = _search_packages(raw)

        if not candidates:
            center_print(f"{YELLOW}  [!] No installed or removed package matches '{raw}'.{RESET}")
            if ask_yes_no(f"{YELLOW}  [?] Scan your home folder for leftover files named '{raw}' instead?{RESET}"):
                candidates = [(None, raw)]
                break
            continue

        break

    if len(candidates) == 1:
        pm, pkg = candidates[0]
        center_print(f"  {GREEN}[✓]{RESET}  {'Found' if pm else 'Name'}: {BOLD}{pkg}{RESET}")
        print()
    else:
        center_print(f"{YELLOW}  [!] Multiple packages matching '{raw}':{RESET}\n")
        for i, (pm, name) in enumerate(candidates, 1):
            center_print(f"  {GREEN}{BOLD}[{i}]{RESET}  {name:<35}  {DIM}({_PM_LABELS[pm]}){RESET}")
        print()
        center_print(f"  {RED}{BOLD}[0]{RESET}  Cancel")
        print()
        choice = ask_choice([str(i) for i in range(len(candidates) + 1)])
        if choice == "0":
            center_print(f"{YELLOW}  [-] Cancelled.{RESET}")
            wait_for_enter()
            return
        pm, pkg = candidates[int(choice) - 1]
        print()
        center_print(f"  {GREEN}[✓]{RESET}  Selected: {BOLD}{pkg}{RESET}")
        print()

    if _is_critical_package(pkg) or (pm == "snap" and _is_critical_snap(pkg)):
        center_print(f"{RED}  [✗] BLOCKED: '{pkg}' is a critical system package.{RESET}")
        center_print(f"{RED}       Removing it could render your system unbootable.{RESET}")
        wait_for_enter()
        return

    print()
    center_print(f"{CYAN}  [*] Analyzing '{pkg}'...{RESET}")
    print()

    if pm is None:
        center_print(f"{YELLOW}  [!] '{pkg}' is not a package known to APT, Snap, or Flatpak.{RESET}")
        center_print(f"{DIM}       Scanning for residual files only...{RESET}")
        print()
    else:
        center_print(f"  {GREEN}[✓]{RESET}  Found via {BOLD}{_PM_LABELS[pm]}{RESET}")
        print()

    normal_rdeps: list[str] = []
    if pm == "apt":
        center_print(f"{CYAN}  [*] Checking reverse dependencies...{RESET}")
        # Critical dependents are listed too, not blocked here: the APT
        # simulation below blocks if one of them would really be removed.
        normal_rdeps = sorted(_get_apt_reverse_deps(pkg))

        if normal_rdeps:
            print()
            center_print(f"{YELLOW}{BOLD}  [!] WARNING: The following installed packages depend on '{pkg}':{RESET}")
            for dep in normal_rdeps[:20]:
                center_print(f"      {YELLOW}→  {dep}{RESET}")
            if len(normal_rdeps) > 20:
                center_print(f"      {DIM}... and {len(normal_rdeps) - 20} more{RESET}")
            print()
            center_print(f"{YELLOW}  [!] These packages may break or be removed alongside '{pkg}'. The APT check below shows which.{RESET}")
            print()
            if not ask_yes_no(f"{RED}  [?] Proceed despite dependent packages?{RESET}", default_no=True):
                print()
                center_print(f"{YELLOW}  [-] Aborted: No changes made.{RESET}")
                wait_for_enter()
                return
        else:
            # Not "safe": the APT simulation below decides what would go.
            center_print(f"  {GREEN}[✓]{RESET}  No installed package depends on it.")
        print()

    center_print(f"{CYAN}  [*] Scanning for residual files and directories...{RESET}")
    print()
    # Foreign-architecture packages ("libgl1:i386") keep the same folders.
    kept: list[tuple[Path, str]] = []
    installed = _installed_copies()
    for failed_pm in sorted(installed.get("failed", set())):
        center_print(f"{YELLOW}  [!] Could not check installed {_PM_PLURALS[failed_pm]} ({_PM_QUERY_NAMES[failed_pm]} failed).{RESET}")
        center_print(f"{YELLOW}      Folders that could belong to them are kept.{RESET}")
    residuals = _collect_residuals(pkg.split(":")[0], pm=pm, installed=installed, kept=kept)
    protected = [(p, why) for p, why in kept if why == _PROTECTED_REASON]
    in_use = [(p, why) for p, why in kept if why != _PROTECTED_REASON]
    home = get_user_home()
    for group, heading in (
        (in_use, f"Kept {len(in_use)} folder(s) that another installed copy still uses:"),
        (protected, f"Not offered: {len(protected)} protected folder(s), never deleted:"),
    ):
        if not group:
            continue
        center_print(f"{CYAN}  [i] {heading}{RESET}")
        for path, reason in group:
            shown = f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)
            center_print(f"      {DIM}{shown}  ({reason}){RESET}")
        print()

    if residuals:
        center_print(f"{YELLOW}  [!] Residual footprint found:{RESET}\n")
        total_res = 0
        for i, r in enumerate(residuals, 1):
            center_print(f"  {GREEN}[{i}]{RESET}  {r['label']:<45}  {YELLOW}{r['size_fmt']}{RESET}")
            total_res += r["size_bytes"]
        print()
        _divider()
        center_print(f"  Total residual size:  {YELLOW}{BOLD}{format_size(total_res)}{RESET}")
        print()
    else:
        center_print(f"  {GREEN}[✓]{RESET}  No residual files found.")
        print()

    if pm is None and not residuals:
        center_print(f"{GREEN}  [✓] Nothing to remove. System is already clean.{RESET}")
        wait_for_enter()
        return

    if state.IS_DRY_RUN:
        center_print(f"{YELLOW}  [i] DRY RUN ACTIVE. No packages will be removed — simulation only.{RESET}")
    else:
        center_print(f"{RED}  [!] WARNING: PURGE IS PERMANENT.{RESET}")
    print()

    extra = 0
    if pm in ("apt", "apt-rc"):
        # Simulate exactly the command that will run, so every package
        # APT would take with it is shown before asking.
        center_print(f"{CYAN}  [*] Asking APT what purging '{pkg}' would change...{RESET}")
        sim = _simulate_apt_purge(pkg, autoremove=(pm == "apt"))
        if sim is None:
            center_print(f"{RED}  [✗] Could not simulate the removal with APT. Nothing was removed.{RESET}")
            wait_for_enter()
            return
        removed, installed = sim
        critical = [p for p in removed if _is_critical_package(p)]
        if critical:
            center_print(f"{RED}{BOLD}  [✗] HARD BLOCK: APT would also remove CRITICAL system packages:{RESET}")
            for p in critical:
                center_print(f"      {RED}→  {p}{RESET}")
            center_print(f"{RED}       Operation aborted to protect system integrity.{RESET}")
            wait_for_enter()
            return
        extra = len([p for p in removed if p.split(":")[0] != pkg.split(":")[0]])
        print()
        center_print(f"{YELLOW}  [!] APT would purge {len(removed)} package(s), config files included:{RESET}")
        for p in removed:
            tag = "" if p.split(":")[0] == pkg.split(":")[0] else f"  {YELLOW}(also removed){RESET}"
            center_print(f"      {DIM}→{RESET}  {p}{tag}")
        if installed:
            center_print(f"{YELLOW}  [!] APT would also install:{RESET}")
            for p in installed:
                center_print(f"      {DIM}+{RESET}  {p}")
        print()

    if pm == "snap":
        # No --purge: snapd saves its automatic snapshot of the snap's
        # data on removal, unless automatic snapshots are turned off.
        center_print(f"{CYAN}  [i] snapd saves a snapshot of '{pkg}' data when it is removed{RESET}")
        center_print(f"{CYAN}      (kept for 31 days by default, unless automatic snapshots are off).{RESET}")
        _snap_restore_hint(pkg)
        print()

    if pm is not None:
        others = f" and the {extra} other package(s) listed above" if extra else ""
        if pm == "apt-rc":
            prompt = f"Purge the config files '{pkg}' left in the system now?"
        else:
            prompt = f"Remove '{pkg}'{others} via {_PM_LABELS[pm]} now?"
        if state.IS_DRY_RUN:
            prompt = f"Simulate removal of '{pkg}'{others}?"
        if ask_yes_no(f"{YELLOW}  [?] {prompt}{RESET}"):
            print()
            center_print(f"{CYAN}  [*] {'Removing' if not state.IS_DRY_RUN else 'Simulating removal of'} '{pkg}'...{RESET}\n")
            ok = False
            if pm == "apt":
                # Same command as the simulation shown above.
                ok = _run(["apt-get", "purge", "--autoremove", "-y", pkg], use_sudo=True)
            elif pm == "apt-rc":
                # Nothing is installed any more, so nothing can be
                # autoremoved: only the leftover config files go.
                ok = _run(["apt-get", "purge", "-y", pkg], use_sudo=True)
            elif pm == "snap":
                ok = _run(["snap", "remove", pkg], use_sudo=True)
            elif pm == "flatpak":
                ok = _run(["flatpak", "uninstall", "-y", pkg], use_sudo=True)

            status = f"{GREEN}[✓]{RESET}" if ok else f"{RED}[✗]{RESET}"
            if not ok:
                msg = "removal encountered an error"
            elif state.IS_DRY_RUN:
                msg = "would be removed. Nothing was changed"
            else:
                msg = "removed successfully"
            center_print(f"  {status}  '{pkg}' {msg}.")
            if ok and pm == "snap" and not state.IS_DRY_RUN:
                _snap_restore_hint(pkg)
            print()

            if residuals and ok:
                _pick_and_delete_residuals(residuals)
        else:
            print()
            center_print(f"{YELLOW}  [-] Package removal skipped.{RESET}")
            print()
            center_print(f"{YELLOW}  [-] Residual files preserved.{RESET}")

    elif residuals:
        _pick_and_delete_residuals(residuals)

    wait_for_enter()
