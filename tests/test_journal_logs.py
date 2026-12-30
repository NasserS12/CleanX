"""Journal vacuum input. The accepted forms were checked against
journalctl 259: it takes "2" as 2 seconds, "1m" as 1 minute (and "1M"
as 1 month), "0" as no limit, and a size without suffix as bytes, so
those are refused here instead of being passed on."""
import subprocess

import pytest

from core import state
from modules import journal_logs as jl


@pytest.mark.parametrize("raw, expected", [
    ("2weeks", "2weeks"),
    ("2 weeks", "2weeks"),
    ("1week", "1week"),
    ("2w", "2w"),
    ("10days", "10days"),
    ("3d", "3d"),
    ("36h", "36h"),
    ("90min", "90min"),
    ("1month", "1month"),
    ("6months", "6months"),
    ("1y", "1y"),
    ("1.5weeks", "1.5weeks"),
    ("2WEEKS", "2weeks"),
])
def test_valid_time_limits(raw, expected):
    assert jl._parse_time_limit(raw) == expected


@pytest.mark.parametrize("raw", [
    "2",          # journalctl: 2 seconds
    "1m", "1M",   # minute vs month: too easy to mix up
    "30s", "10sec",
    "0d", "0",    # zero means "no limit" to journalctl
    "-1d", "abc", "2 weeks ago", "1w 2d", "2weeks; rm -rf /", "",
])
def test_invalid_time_limits(raw):
    assert jl._parse_time_limit(raw) is None


@pytest.mark.parametrize("raw, expected", [
    ("500M", "500M"), ("500m", "500M"), ("500MB", "500M"), ("500 MiB", "500M"),
    ("1G", "1G"), ("1.5g", "1.5G"), ("2T", "2T"), ("800K", "800K"),
])
def test_valid_size_limits(raw, expected):
    assert jl._parse_size_limit(raw) == expected


@pytest.mark.parametrize("raw", ["500", "0M", "0", "1X", "M", "-1G", "1G 2M", ""])
def test_invalid_size_limits(raw):
    assert jl._parse_size_limit(raw) is None


@pytest.fixture
def screen(monkeypatch):
    runs = []
    monkeypatch.setattr(state, "HAS_SUDO_PERM", True)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    monkeypatch.setattr(jl, "wait_for_enter", lambda: None)
    monkeypatch.setattr(jl, "ask_yes_no", lambda p, default_no=True: True)
    monkeypatch.setattr(jl, "_run", lambda cmd, use_sudo=False: runs.append(cmd) or True)
    monkeypatch.setattr(jl.time, "sleep", lambda s: None)
    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "Archived and active journals take up 1.2G.")
    return runs


def answers(monkeypatch, choice, *lines):
    monkeypatch.setattr(jl, "ask_choice", lambda options: choice)
    it = iter(lines)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(it))


def test_time_default_is_two_weeks_and_says_so(screen, monkeypatch, capsys):
    answers(monkeypatch, "1", "")
    jl.manage_journal_logs()
    assert screen == [["journalctl", "--vacuum-time=2weeks"]]
    assert "2weeks" in capsys.readouterr().out


def test_bad_time_is_asked_again_not_run(screen, monkeypatch, capsys):
    answers(monkeypatch, "1", "2", "1m", "10days")
    jl.manage_journal_logs()
    assert screen == [["journalctl", "--vacuum-time=10days"]]


def test_size_is_normalized(screen, monkeypatch):
    answers(monkeypatch, "2", "300mb")
    jl.manage_journal_logs()
    assert screen == [["journalctl", "--vacuum-size=300M"]]


def test_size_default_unchanged(screen, monkeypatch):
    answers(monkeypatch, "2", "")
    jl.manage_journal_logs()
    assert screen == [["journalctl", "--vacuum-size=500M"]]


def test_ctrl_c_at_the_limit_prompt_runs_nothing(screen, monkeypatch):
    monkeypatch.setattr(jl, "ask_choice", lambda options: "1")

    def interrupt(prompt=""):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)
    jl.manage_journal_logs()
    assert screen == []


@pytest.mark.parametrize("raw, number", [("1m", "1"), ("3M", "3"), ("2 m", "2")])
def test_m_alone_gets_its_own_explanation(screen, monkeypatch, capsys, raw, number):
    answers(monkeypatch, "1", raw, "")
    jl.manage_journal_logs()
    assert f'"m" is unclear: type {number}min or {number}month.' in capsys.readouterr().out


def test_other_bad_time_keeps_the_general_hint(screen, monkeypatch, capsys):
    answers(monkeypatch, "1", "2", "")
    jl.manage_journal_logs()
    out = capsys.readouterr().out
    assert "Use a number and a unit" in out
    assert "unclear" not in out


def test_dry_run_question_shows_the_limit(screen, monkeypatch):
    asked = []
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    monkeypatch.setattr(jl, "ask_yes_no", lambda p, default_no=True: asked.append(p) or False)
    answers(monkeypatch, "1", "")
    jl.manage_journal_logs()
    assert any("Simulate vacuum with limit '2weeks'?" in p for p in asked)
