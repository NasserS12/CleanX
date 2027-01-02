import subprocess

import pytest

from modules import program_removal as pr
from tests import test_program_removal_rc as rc

system = rc.system  # reuse the fake package managers fixture


# Packages that only share a prefix with a critical one. The old
# startswith() rule blocked all of them.
@pytest.mark.parametrize("name", [
    "python3-pip",
    "python3-venv",
    "bash-completion",
    "dbus-x11",
    "dbus-user-session",
    "libc6-dev",
    "gnome-shell-extension-appindicator",
    "xserver-xorg-video-intel",
    "network-manager-openvpn",
    "apt-transport-https",
    "sudo-ldap-doc",
    "sudo-common",
    "initscripts-extra",
    "ubuntu-wallpapers",
    # Share a name with a critical package added in v1.2.1.
    "polkitd-pkla",
    "ca-certificates-java",
    "flatpak-builder",
    "lvm2-dbusd",
    "gdm3-theme",
    "lightdm-settings",
    "kubuntu-wallpapers",
    "linux-firmware",
    # Headers of one kernel version: safe to remove. The running kernel's
    # headers are still caught by the APT simulation (see below).
    "linux-headers-7.0.0-31-generic", "linux-headers-7.0.0-31",
])
def test_prefix_lookalikes_are_not_critical(name):
    assert not pr._is_critical_package(name)


@pytest.mark.parametrize("name", [
    # exact names
    "python3", "bash", "dbus", "libc6", "libc6:i386", "systemd", "apt", "sudo", "sudo-rs",
    "ubuntu-desktop", "ubuntu-desktop-minimal", "ubuntu-minimal",
    # kernels and their modules, any version or flavour
    "linux-image-7.0.0-56-generic", "linux-image-generic-hwe-26.04",
    "linux-modules-7.0.0-56-generic", "linux-modules-extra-7.0.0-56-generic",
    # bootloaders and Secure Boot
    "grub-pc", "grub-efi-amd64-signed", "grub-common", "grub2-common",
    "shim", "shim-signed", "systemd-boot",
    # builds the initramfs every kernel needs to boot
    "initramfs-tools", "initramfs-tools-core", "dracut", "dracut-core",
    # unlocks an encrypted root filesystem at boot
    "systemd-cryptsetup",
])
def test_boot_and_core_packages_are_critical(name):
    assert pr._is_critical_package(name)


def test_prefix_entries_end_with_a_dash():
    # A prefix without "-" (like the old "python3") swallows unrelated
    # packages; exact names belong in _CRITICAL_PACKAGES.
    assert all(p.endswith("-") for p in pr._CRITICAL_PREFIXES)


def test_lookalike_package_reaches_the_confirm_prompt(system, monkeypatch):
    system["sim"]["vlc"] = (0, "Purg vlc [1]\nPurg python3-pip [1]\nPurg bash-completion [1]\n")
    rc.type_in(monkeypatch, "vlc")
    rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == [["apt-get", "purge", "--autoremove", "-y", "vlc"]]


# `apt-cache rdepends --installed firefox` on Ubuntu 26.04 lists
# ubuntu-desktop-minimal, which only Recommends firefox; purging firefox
# does not remove it.
RDEPENDS_FIREFOX = "firefox\nReverse Depends:\n  ubuntu-desktop-minimal\n  hunspell-en-us\n  ubuntu-desktop-minimal\n"


def with_rdepends(monkeypatch, output):
    """Make `apt-cache rdepends` print `output`; record its arguments."""
    seen = []
    inner = subprocess.run

    def fake(cmd, *args, **kwargs):
        if cmd[:2] == ["apt-cache", "rdepends"]:
            seen.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, output, "")
        return inner(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake)
    return seen


def test_rdepends_asks_only_for_real_dependencies(system, monkeypatch):
    seen = with_rdepends(monkeypatch, "vlc\nReverse Depends:\n")
    pr._get_apt_reverse_deps("vlc")
    flags = set(seen[0])
    assert {"--installed", "--no-recommends", "--no-suggests", "--no-enhances",
            "--no-conflicts", "--no-breaks", "--no-replaces"} <= flags


def test_critical_reverse_dependency_alone_does_not_block(system, monkeypatch, capsys):
    # The APT simulation removes only vlc, so nothing critical goes.
    with_rdepends(monkeypatch, RDEPENDS_FIREFOX.replace("firefox", "vlc"))
    rc.type_in(monkeypatch, "vlc")
    rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == [["apt-get", "purge", "--autoremove", "-y", "vlc"]]
    assert "will break CRITICAL" not in capsys.readouterr().out


def test_simulation_still_blocks_when_critical_package_would_go(system, monkeypatch):
    with_rdepends(monkeypatch, "vlc\nReverse Depends:\n  ubuntu-desktop-minimal\n")
    system["sim"]["vlc"] = (0, "Purg vlc [1]\nPurg ubuntu-desktop-minimal [1]\n")
    rc.type_in(monkeypatch, "vlc")
    rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == []


# v1.2.1: without these names, removing them was blocked only when the
# APT simulation happened to take ubuntu-desktop-minimal along (gdm3,
# ca-certificates), or not at all (polkitd).
@pytest.mark.parametrize("name", [
    # login screens
    "gdm3", "lightdm", "sddm",
    # graphical admin prompts
    "polkitd", "policykit-1",
    # HTTPS, apt over HTTPS
    "ca-certificates",
    # encrypted and LVM root filesystems
    "cryptsetup", "cryptsetup-initramfs", "lvm2",
    "flatpak",
    # kernel metapackages
    "linux-generic", "linux-generic-hwe-26.04", "linux-virtual", "linux-virtual-hwe-26.04",
    "linux-lowlatency", "linux-lowlatency-hwe-26.04", "linux-oem-26.04",
    "linux-aws", "linux-aws-edge", "linux-azure", "linux-azure-fde", "linux-gcp",
    "linux-oracle", "linux-ibm", "linux-kvm", "linux-nvidia", "linux-nvidia-lowlatency",
    "linux-realtime", "linux-raspi",
    # headers metapackages (by exact name), signed kernels (any)
    "linux-headers-generic", "linux-headers-virtual", "linux-headers-lowlatency",
    "linux-headers-aws", "linux-headers-azure", "linux-headers-azure-fde",
    "linux-headers-gcp", "linux-headers-gke", "linux-headers-ibm", "linux-headers-kvm",
    "linux-headers-nvidia", "linux-headers-nvidia-bos", "linux-headers-oracle",
    "linux-headers-raspi", "linux-headers-realtime", "linux-headers-vmware",
    "linux-signed-image-generic", "linux-signed-generic",
    # server metapackages
    "ubuntu-server", "ubuntu-server-minimal", "ubuntu-standard",
    # desktop metapackages of the Ubuntu flavours
    "kubuntu-desktop", "xubuntu-desktop", "xubuntu-desktop-minimal", "xubuntu-core",
    "lubuntu-desktop", "lubuntu-desktop-minimal", "ubuntu-mate-desktop", "ubuntu-mate-core",
    "ubuntu-budgie-desktop", "ubuntu-budgie-desktop-minimal", "ubuntustudio-desktop",
    "ubuntustudio-desktop-core", "ubuntukylin-desktop", "ubuntu-unity-desktop",
    "edubuntu-desktop", "edubuntu-desktop-minimal", "ubuntucinnamon-desktop",
    "ubuntucinnamon-desktop-minimal",
])
def test_v1_2_1_system_packages_are_critical(name):
    assert pr._is_critical_package(name)


@pytest.mark.parametrize("name", ["gdm3", "polkitd", "ca-certificates", "linux-headers-generic"])
def test_v1_2_1_packages_are_blocked_on_screen(system, monkeypatch, name):
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("apt", name)])
    rc.type_in(monkeypatch, name)
    asked = rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == []
    assert asked == []


def test_no_dependents_is_not_called_safe(system, monkeypatch, capsys):
    # Nothing depends on it, but only the APT simulation can say what
    # the removal takes along; the screen must not call it safe first.
    with_rdepends(monkeypatch, "vlc\nReverse Depends:\n")
    rc.type_in(monkeypatch, "vlc")
    rc.answer_yes(monkeypatch, answer=False)
    pr.remove_program_and_residuals()
    out = capsys.readouterr().out
    assert "No installed package depends on it" in out
    assert "Safe to remove" not in out
    assert out.index("No installed package depends on it") < out.index("Asking APT")


def test_old_kernel_headers_reach_the_confirm_prompt(system, monkeypatch):
    system["sim"]["linux-headers-7.0.0-31-generic"] = (
        0, "Purg linux-headers-7.0.0-31-generic [1]\nPurg linux-headers-7.0.0-31 [1]\n")
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("apt", "linux-headers-7.0.0-31-generic")])
    rc.type_in(monkeypatch, "linux-headers-7.0.0-31-generic")
    rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == [["apt-get", "purge", "--autoremove", "-y", "linux-headers-7.0.0-31-generic"]]


@pytest.mark.parametrize("name", ["linux-headers-7.0.0-56-generic", "linux-headers-generic-hwe-26.04"])
def test_headers_the_kernel_metapackage_needs_are_blocked_by_the_simulation(system, monkeypatch, name):
    # Real `apt-get -s purge --autoremove` output on Ubuntu 26.04: purging
    # the running kernel's headers, or the hwe headers metapackage, also
    # takes linux-generic-hwe-26.04.
    system["sim"][name] = (0, f"Purg linux-generic-hwe-26.04 [7.0.0-56.56]\nPurg {name} [7.0.0-56.56]\n")
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("apt", name)])
    rc.type_in(monkeypatch, name)
    rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == []
