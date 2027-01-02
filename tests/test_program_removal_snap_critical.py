"""snapd is critical as a deb and as a snap; the base and content snaps
that other snaps are built on are critical on the snap side."""
import subprocess

import pytest

from modules import program_removal as pr
from tests import test_program_removal_rc as rc

system = rc.system  # reuse the fake package managers fixture

SNAP_LIST = (
    "Name Version Rev Tracking Publisher Notes\n"
    "core22 20261106 3177 latest/stable canonical** base\n"
    "snapd 2.78 28332 latest/stable canonical** snapd\n"
    "htop 3.5.3 6664 latest/stable maxiberta* -\n"
)


def test_snapd_is_a_critical_package():
    # Purging the snapd deb deletes every snap and /var/lib/snapd.
    assert pr._is_critical_package("snapd")


@pytest.mark.parametrize("name", [
    "snapd", "bare", "core", "core18", "core20", "core22", "core24", "core26",
    "gnome-3-28-1804", "gnome-42-2204", "gnome-46-2404", "mesa-2404",
    "gtk-common-themes",
])
def test_base_and_content_snaps_are_critical(name):
    assert pr._is_critical_snap(name)


@pytest.mark.parametrize("name", ["firefox", "htop", "brave", "snap-store", "snapd-desktop-integration",
                                  "corectrl", "core-keeper", "core22x", "coreutils"])
def test_ordinary_snaps_are_not_critical(name):
    assert not pr._is_critical_snap(name)


@pytest.mark.parametrize("name", ["gnome-calculator", "mesa-utils", "bare-metal-tools"])
def test_snap_rule_does_not_block_apt_packages(name):
    assert not pr._is_critical_package(name)


def with_snaps(monkeypatch):
    inner = subprocess.run

    def fake(cmd, *args, **kwargs):
        if cmd[:2] == ["snap", "list"]:
            return subprocess.CompletedProcess(cmd, 0, SNAP_LIST, "")
        return inner(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake)


@pytest.mark.parametrize("name", ["core22", "snapd"])
def test_critical_snap_is_blocked_before_anything_runs(system, monkeypatch, capsys, name):
    with_snaps(monkeypatch)
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("snap", name)])
    rc.type_in(monkeypatch, name)
    asked = rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == []
    assert asked == []
    assert "BLOCKED" in capsys.readouterr().out


def test_snapd_deb_is_blocked_before_anything_runs(system, monkeypatch, capsys):
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("apt", "snapd")])
    rc.type_in(monkeypatch, "snapd")
    asked = rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == []
    assert asked == []
    assert "BLOCKED" in capsys.readouterr().out


def test_ordinary_snap_still_reaches_the_removal(system, monkeypatch):
    with_snaps(monkeypatch)
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("snap", "htop")])
    rc.type_in(monkeypatch, "htop")
    rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert len(system["run"]) == 1 and system["run"][0][:2] == ["snap", "remove"]
