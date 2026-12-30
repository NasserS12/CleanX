"""_run(): timeouts. Killing a package manager halfway can leave
packages half-configured, so apt/dpkg/snap/flatpak run without a time
limit; everything else keeps the 60-second default."""
import subprocess

import pytest

from core import fs_utils, state


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_run(cmd, **kwargs):
        seen.append((cmd, kwargs.get("timeout", "missing")))
        return subprocess.CompletedProcess(cmd, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    return seen


@pytest.mark.parametrize("cmd", [
    ["apt-get", "autoremove", "--purge", "-y"],
    ["apt-get", "purge", "--autoremove", "-y", "vlc"],
    ["apt", "purge", "-y", "vlc"],
    ["dpkg", "--purge", "vlc"],
    ["snap", "remove", "firefox", "--revision=9278"],
    ["flatpak", "uninstall", "-y", "org.gimp.GIMP"],
])
def test_package_managers_have_no_time_limit(calls, cmd):
    assert fs_utils._run(cmd, use_sudo=True)
    assert calls == [(["sudo", *cmd], None)]


@pytest.mark.parametrize("cmd", [["sync"], ["journalctl", "--vacuum-time=2weeks"], ["sh", "-c", "true"]])
def test_other_commands_keep_the_default(calls, cmd):
    fs_utils._run(cmd, use_sudo=True)
    assert calls == [(["sudo", *cmd], 60)]


def test_explicit_timeout_wins(calls):
    fs_utils._run(["swapoff", "/swap.img"], True, timeout=None)
    fs_utils._run(["apt-get", "clean"], True, timeout=600)
    assert calls == [(["sudo", "swapoff", "/swap.img"], None), (["sudo", "apt-get", "clean"], 600)]


def test_already_sudo_prefixed_package_manager_is_detected(calls):
    fs_utils._run(["sudo", "apt-get", "clean"])
    assert calls == [(["sudo", "apt-get", "clean"], None)]


def test_timeout_is_reported_as_failure(monkeypatch):
    def slow(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(subprocess, "run", slow)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    assert fs_utils._run(["sync"]) is False


def test_dry_run_runs_nothing(monkeypatch, calls):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    assert fs_utils._run(["apt-get", "autoremove", "--purge", "-y"], True)
    assert calls == []
