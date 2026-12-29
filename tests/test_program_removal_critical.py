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
    "linux-headers-7.0.0-31-generic",   # headers of an old kernel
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
