import subprocess

import pytest

from core import state
from modules import snap_cleanup as sc

# `snap list --all` layout from Ubuntu 26.04 (snapd 2.78): Name,
# Version, Rev, Tracking, Publisher, Notes. Empty cells print as "-",
# and Notes is a comma-separated list.
SNAP_LIST = """\
Name                       Version                         Rev    Tracking         Publisher      Notes
core22                     20261106                        3177   latest/stable    canonical**    base
core22                     20261023                        3150   latest/stable    canonical**    base,disabled
firefox                    162.0-1                         9322   latest/stable/…  mozilla**      -
firefox                    161.0-1                         9278   latest/stable/…  mozilla**      disabled
disabled-dock              1.0                             12     latest/stable    someone        -
gnome-42-2204              0+git.4982e7b-sdk0+git.69b626a  263    latest/stable    canonical**    -
my-tool                    0.1                             x2     -                -              -
my-tool                    0.1                             x1     -                -              disabled
oddver                     2.0-disabled                    44     latest/edge      someone        -
"""


def test_parses_revision_column_and_notes_only():
    assert sc._parse_disabled_revisions(SNAP_LIST) == [
        ("core22", "3150"),
        ("firefox", "9278"),
        ("my-tool", "x1"),
    ]


def test_word_disabled_outside_notes_is_ignored():
    found = sc._parse_disabled_revisions(SNAP_LIST)
    assert all(name not in ("disabled-dock", "oddver") for name, _ in found)


@pytest.mark.parametrize("line", [
    "brokenline disabled",                                       # too few columns
    "foo 1.0 abc latest/stable pub disabled",                    # revision not a number
    "foo 1.0 12 latest/stable pub disabledish",                  # not the note itself
])
def test_malformed_or_lookalike_lines_are_skipped(line):
    assert sc._parse_disabled_revisions("Name Version Rev Tracking Publisher Notes\n" + line + "\n") == []


def test_empty_output():
    assert sc._parse_disabled_revisions("") == []


def run_scrubber(monkeypatch, runs):
    monkeypatch.setattr(state, "HAS_SUDO_PERM", True)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    monkeypatch.setattr(sc, "wait_for_enter", lambda: None)
    monkeypatch.setattr(sc, "ask_yes_no", lambda p, default_no=True: True)
    monkeypatch.setattr(sc, "_run", lambda cmd, use_sudo=False: runs.append(cmd) or True)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: SNAP_LIST)
    sc.clean_snap_old_versions()


def test_removes_exactly_the_disabled_revisions(monkeypatch):
    runs = []
    run_scrubber(monkeypatch, runs)
    assert runs == [
        ["snap", "remove", "core22", "--revision=3150"],
        ["snap", "remove", "firefox", "--revision=9278"],
        ["snap", "remove", "my-tool", "--revision=x1"],
    ]


def test_screen_says_current_versions_stay_and_revert_is_lost(monkeypatch, capsys):
    run_scrubber(monkeypatch, [])
    out = capsys.readouterr().out
    assert "The current versions stay." in out
    assert 'You will not be able to go back to these old versions with "snap revert".' in out
