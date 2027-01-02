"""A snap is removed without --purge, so snapd keeps its automatic
snapshot, and the screen says how to get the data back."""
import subprocess

import pytest

from core import state
from modules import program_removal as pr
from tests import test_program_removal_rc as rc

system = rc.system  # reuse the fake package managers fixture


@pytest.fixture
def htop(system, monkeypatch):
    inner = subprocess.run

    def fake(cmd, *args, **kwargs):
        if cmd[:2] == ["snap", "list"]:
            return subprocess.CompletedProcess(cmd, 0, "Name Version Rev Tracking Publisher Notes\nhtop 3.5.3 6664 latest/stable maxiberta* -\n", "")
        return inner(cmd, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", fake)
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("snap", "htop")])
    rc.type_in(monkeypatch, "htop")
    return system


def run_screen(monkeypatch, capsys, answer=True):
    seen = {}

    def ask(prompt, default_no=True):
        seen.setdefault("before_question", capsys.readouterr().out)
        seen.setdefault("question", prompt)
        return answer

    monkeypatch.setattr(pr, "ask_yes_no", ask)
    pr.remove_program_and_residuals()
    seen["after"] = capsys.readouterr().out
    return seen


@pytest.mark.parametrize("dry_run", [False, True])
def test_snap_is_removed_without_purge(htop, monkeypatch, capsys, dry_run):
    monkeypatch.setattr(state, "IS_DRY_RUN", dry_run)
    run_screen(monkeypatch, capsys)
    assert htop["run"] == [["snap", "remove", "htop"]]


@pytest.mark.parametrize("dry_run", [False, True])
def test_the_screen_says_a_snapshot_is_kept_before_asking(htop, monkeypatch, capsys, dry_run):
    monkeypatch.setattr(state, "IS_DRY_RUN", dry_run)
    seen = run_screen(monkeypatch, capsys, answer=False)
    before = seen["before_question"]
    assert "snapshot" in before
    assert "snap saved htop" in before
    assert "sudo snap restore <set-id> htop" in before


def test_after_the_removal_it_says_how_to_restore(htop, monkeypatch, capsys):
    seen = run_screen(monkeypatch, capsys)
    after = seen["after"]
    assert "'htop' removed successfully" in after
    assert "snap saved htop" in after
    assert "sudo snap restore <set-id> htop" in after


def test_no_restore_hint_when_the_removal_failed(htop, monkeypatch, capsys):
    monkeypatch.setattr(pr, "_run", lambda cmd, use_sudo=False: False)
    seen = run_screen(monkeypatch, capsys)
    assert "snap restore" not in seen["after"]


def test_apt_removal_says_nothing_about_snapshots(system, monkeypatch, capsys):
    rc.type_in(monkeypatch, "vlc")
    seen = run_screen(monkeypatch, capsys)
    assert "snapshot" not in seen["before_question"] + seen["after"]
