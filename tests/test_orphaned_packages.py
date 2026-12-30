import pytest

from core import state
from modules import orphaned_packages as op

# `apt-get -s autoremove --purge` in the C locale (apt 3.2, Ubuntu resolute).
SIM_PURGE = """\
Reading package lists...
Building dependency tree...
Reading state information...
Solving dependencies...
The following packages will be REMOVED:
  libfoo1* linux-headers-7.0.0-42* linux-headers-7.0.0-42-generic*
0 upgraded, 0 newly installed, 3 to remove and 1 not upgraded.
Purg libfoo1 [1.0-1]
Purg linux-headers-7.0.0-42-generic [7.0.0-42.42]
Purg linux-headers-7.0.0-42 [7.0.0-42.42]
"""

SIM_REMOVE = """\
The following packages will be REMOVED:
  zip
0 upgraded, 0 newly installed, 1 to remove and 1 not upgraded.
Remv zip [3.0-15ubuntu3.1] [ubuntu-desktop-minimal:amd64 ]
Inst zip:i386 (3.0-15ubuntu3.1 Ubuntu:26.04/resolute-updates [i386])
"""


def test_parses_purge_lines_without_star_marker():
    assert op._parse_simulated_removals(SIM_PURGE) == [
        "libfoo1", "linux-headers-7.0.0-42-generic", "linux-headers-7.0.0-42",
    ]


def test_parses_plain_remove_lines_and_ignores_installs():
    assert op._parse_simulated_removals(SIM_REMOVE) == ["zip"]


def test_nothing_to_remove():
    assert op._parse_simulated_removals("0 upgraded, 0 newly installed, 0 to remove.\n") == []


@pytest.fixture
def apt(monkeypatch):
    seen = {"listing": None, "env": None, "run": []}

    def fake_check_output(cmd, *args, **kwargs):
        seen["listing"] = list(cmd)
        seen["env"] = kwargs.get("env")
        return SIM_PURGE

    monkeypatch.setattr(op.subprocess, "check_output", fake_check_output)
    monkeypatch.setattr(op, "_run", lambda cmd, use_sudo=False: seen["run"].append(cmd) or True)
    monkeypatch.setattr(op, "ask_yes_no", lambda *a, **k: True)
    monkeypatch.setattr(op, "wait_for_enter", lambda: None)
    monkeypatch.setattr(state, "HAS_SUDO_PERM", True)
    return seen


def test_listing_simulates_the_purge_in_c_locale(apt):
    op.manage_orphaned_packages()
    assert "--purge" in apt["listing"]
    assert "-s" in apt["listing"] or "--dry-run" in apt["listing"]
    assert apt["env"]["LC_ALL"] == "C"


def test_removal_purges_so_no_rc_packages_are_left(apt):
    op.manage_orphaned_packages()
    assert apt["run"] == [["apt-get", "autoremove", "--purge", "-y"]]


def test_shows_real_package_names(apt, capsys):
    op.manage_orphaned_packages()
    out = capsys.readouterr().out
    assert "libfoo1" in out
    assert "libfoo1*" not in out


def test_screen_explains_what_an_orphan_is(apt, capsys):
    op.manage_orphaned_packages()
    assert "These were installed for other programs, and nothing needs them any more." in capsys.readouterr().out
