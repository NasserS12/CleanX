import subprocess

import pytest

from core import state
from modules import program_removal as pr

# Real `dpkg-query -W -f='${db:Status-Abbrev} ${binary:Package}\n'` lines
# from a system with removed-but-not-purged packages.
DPKG_STATUS = (
    "ii  vlc\n"
    "rc  evolution\n"
    "rc  evolution-common\n"
    "rc  bogofilter\n"
    "rc  firefox\n"
    "rc  grub-pc\n"
    "rc  libgl1:i386\n"
    "iU  half-configured-pkg\n"
)


@pytest.fixture
def system(monkeypatch, tmp_path):
    """Fake package managers and home folder. Records every command.
    `sim` maps a package to the output of `apt-get -s purge`; by
    default the simulation removes only that package."""
    calls, run_cmds, envs = [], [], []
    sim: dict[str, tuple[int, str]] = {}

    def fake_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        envs.append(kwargs.get("env"))
        if cmd[:3] == ["apt-get", "-s", "purge"]:
            pkg = cmd[-1]
            code, out = sim.get(pkg, (0, f"Purg {pkg} [1.0-1]\n"))
            return subprocess.CompletedProcess(cmd, code, out, "")
        if cmd[:2] == ["dpkg-query", "-W"] and "db:Status-Abbrev" in cmd[2]:
            return subprocess.CompletedProcess(cmd, 0, DPKG_STATUS, "")
        if cmd[:2] == ["snap", "list"]:
            return subprocess.CompletedProcess(cmd, 0, "Name Version Rev Tracking Publisher Notes\nfirefox 146.0 7000 latest/stable mozilla** -\n", "")
        if cmd[0] == "flatpak":
            raise FileNotFoundError("flatpak")  # not installed, as on a stock Ubuntu
        return subprocess.CompletedProcess(cmd, 1, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(pr, "_run", lambda cmd, use_sudo=False: run_cmds.append(cmd) or True)
    monkeypatch.setattr(pr, "get_user_home", lambda: tmp_path)
    monkeypatch.setattr(pr, "wait_for_enter", lambda: None)
    monkeypatch.setattr(pr.time, "sleep", lambda s: None)
    monkeypatch.setattr(state, "HAS_SUDO_PERM", True)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    return {"calls": calls, "run": run_cmds, "home": tmp_path, "sim": sim, "envs": envs}


def type_in(monkeypatch, *lines):
    it = iter(lines)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(it, ""))


def answer_yes(monkeypatch, answer=True):
    asked = []
    monkeypatch.setattr(pr, "ask_yes_no", lambda p, default_no=True: asked.append(p) or answer)
    return asked


def test_search_offers_removed_packages_with_config_left(system):
    found = pr._search_packages("evo")
    assert ("apt-rc", "evolution") in found
    assert ("apt-rc", "evolution-common") in found


def test_search_still_offers_installed_and_skips_broken_states(system):
    assert ("apt", "vlc") in pr._search_packages("vlc")
    assert pr._search_packages("half") == []


def test_search_keeps_foreign_arch_name(system):
    assert ("apt-rc", "libgl1:i386") in pr._search_packages("libgl")


def test_search_lists_rc_deb_and_installed_snap_separately(system):
    found = pr._search_packages("firefox")
    assert ("apt-rc", "firefox") in found
    assert ("snap", "firefox") in found


def test_removed_package_is_purged_without_autoremove_or_rdepends(system, monkeypatch):
    (system["home"] / ".config" / "evolution").mkdir(parents=True)
    type_in(monkeypatch, "bogofilter")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == [["apt-get", "purge", "-y", "bogofilter"]]
    assert not any(c[:2] == ["apt-cache", "rdepends"] for c in system["calls"])


def test_choice_keeps_the_package_manager_picked(system, monkeypatch):
    # firefox is an rc deb AND an installed snap; picking the snap must
    # remove the snap, not purge the deb.
    type_in(monkeypatch, "firefox")
    found = pr._search_packages("firefox")
    snap_index = found.index(("snap", "firefox")) + 1
    monkeypatch.setattr(pr, "ask_choice", lambda options: str(snap_index))
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert ["snap", "remove", "firefox"] in system["run"]  # no --purge since v1.2.1
    assert ["apt-get", "purge", "-y", "firefox"] not in system["run"]


def test_removed_bootloader_package_is_still_blocked(system, monkeypatch):
    type_in(monkeypatch, "grub-pc")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == []


def test_unknown_name_offers_residual_only_scan(system, monkeypatch):
    leftover = system["home"] / ".config" / "vivaldi"
    leftover.mkdir(parents=True)
    deleted = []
    monkeypatch.setattr(pr, "delete_path_content", lambda p, delete_root=False: deleted.append(p) or True)
    type_in(monkeypatch, "vivaldi", "all")  # then pick every leftover
    asked = answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert any("leftover files" in p for p in asked)
    assert leftover in deleted
    assert system["run"] == []  # no package command for a name-only scan


def test_declining_residual_only_scan_changes_nothing(system, monkeypatch):
    (system["home"] / ".config" / "vivaldi").mkdir(parents=True)
    deleted = []
    monkeypatch.setattr(pr, "delete_path_content", lambda p, delete_root=False: deleted.append(p) or True)
    type_in(monkeypatch, "vivaldi", "")
    answer_yes(monkeypatch, answer=False)
    pr.remove_program_and_residuals()
    assert deleted == []
    assert system["run"] == []


def test_installed_package_removal_autoremoves_with_purge(system, monkeypatch):
    type_in(monkeypatch, "vlc")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    # One command: exactly what was simulated and shown. "purge"
    # also purges the packages that --autoremove takes with it.
    assert system["run"] == [["apt-get", "purge", "--autoremove", "-y", "vlc"]]


# Real `apt-get -s purge --autoremove alsa-base` from the user's machine.
SIM_ALSA = """\
The following packages will be REMOVED:
  alsa-base* linux-sound-base* ubuntu-desktop-minimal*
0 upgraded, 0 newly installed, 3 to remove and 1 not upgraded.
Purg ubuntu-desktop-minimal [1.570.4]
Purg alsa-base [1.0.25+dfsg-0ubuntu9]
Purg linux-sound-base [1.0.25+dfsg-0ubuntu9]
"""

SIM_VLC = """\
Purg vlc [3.0.21-1]
Purg vlc-plugin-base [3.0.21-1]
Purg vlc-plugin-qt [3.0.21-1]
Inst libvlc-bin (3.0.21-1 Ubuntu:26.04/resolute [amd64])
"""


def test_simulation_shows_every_package_apt_would_remove(system, monkeypatch, capsys):
    system["sim"]["vlc"] = (0, SIM_VLC)
    type_in(monkeypatch, "vlc")
    asked = answer_yes(monkeypatch, answer=False)
    pr.remove_program_and_residuals()
    out = capsys.readouterr().out
    for name in ("vlc-plugin-base", "vlc-plugin-qt"):
        assert name in out
    assert "libvlc-bin" in out  # APT would also install this
    assert any("2 other" in p for p in asked)
    assert system["run"] == []


def test_simulation_uses_c_locale_without_sudo(system, monkeypatch):
    type_in(monkeypatch, "vlc")
    answer_yes(monkeypatch, answer=False)
    pr.remove_program_and_residuals()
    i = next(i for i, c in enumerate(system["calls"]) if c[:3] == ["apt-get", "-s", "purge"])
    assert system["calls"][i] == ["apt-get", "-s", "purge", "--autoremove", "vlc"]
    assert system["envs"][i]["LC_ALL"] == "C"


def test_simulation_still_runs_in_dry_run(system, monkeypatch, capsys):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    system["sim"]["vlc"] = (0, SIM_VLC)
    type_in(monkeypatch, "vlc")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert "vlc-plugin-qt" in capsys.readouterr().out


def test_blocks_when_simulation_would_remove_a_critical_package(system, monkeypatch, capsys):
    system["sim"]["vlc"] = (0, SIM_ALSA)
    type_in(monkeypatch, "vlc")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == []
    assert "ubuntu-desktop-minimal" in capsys.readouterr().out


def test_nothing_runs_when_simulation_fails(system, monkeypatch, capsys):
    system["sim"]["vlc"] = (100, "")
    type_in(monkeypatch, "vlc")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert system["run"] == []
    assert "simulate" in capsys.readouterr().out.lower()


def test_removed_package_simulation_has_no_autoremove(system, monkeypatch):
    type_in(monkeypatch, "bogofilter")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert ["apt-get", "-s", "purge", "bogofilter"] in system["calls"]
    assert system["run"] == [["apt-get", "purge", "-y", "bogofilter"]]


def test_snap_removal_is_not_simulated_with_apt(system, monkeypatch):
    type_in(monkeypatch, "firefox")
    found = pr._search_packages("firefox")
    monkeypatch.setattr(pr, "ask_choice", lambda options: str(found.index(("snap", "firefox")) + 1))
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert not any(c[:2] == ["apt-get", "-s"] for c in system["calls"])


def test_dry_run_says_would_be_removed_not_removed(system, monkeypatch, capsys):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    type_in(monkeypatch, "vlc")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    out = capsys.readouterr().out
    assert "removed successfully" not in out
    assert "'vlc' would be removed. Nothing was changed." in out


def test_real_mode_still_says_removed(system, monkeypatch, capsys):
    type_in(monkeypatch, "vlc")
    answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert "'vlc' removed successfully." in capsys.readouterr().out
