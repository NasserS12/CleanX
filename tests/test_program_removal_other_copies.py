"""Leftover folders that belong to another installed copy of the same
program are never offered (bug 4 of the v1.2.0 test: removing the APT
firefox offered ~/snap/firefox, the profile of the snap Firefox that
stays installed)."""
import pytest

from modules import program_removal as pr
from tests import test_program_removal_rc as rc

system = rc.system  # reuse the fake package managers fixture


def mkdir(home, rel):
    d = home / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "data").write_text("x")
    return d


def offered(home, pkg, pm, installed):
    return {r["path"].relative_to(home).as_posix() for r in pr._collect_residuals(pkg, pm, installed)}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(pr, "get_user_home", lambda: tmp_path)
    for rel in ("snap/firefox", ".mozilla/firefox", ".var/app/org.mozilla.firefox",
                ".config/Code", "snap/code"):
        mkdir(tmp_path, rel)
    return tmp_path


def copies(apt=(), snap=(), flatpak=(), failed=()):
    return {"apt": set(apt), "snap": set(snap), "flatpak": set(flatpak), "failed": set(failed)}


def test_apt_removal_skips_the_installed_snaps_folder(home):
    got = offered(home, "firefox", "apt", copies(apt={"firefox"}, snap={"firefox"}))
    assert "snap/firefox" not in got


def test_apt_removal_skips_shared_folders_while_another_copy_stays(home):
    # The snap Firefox can import ~/.mozilla, and a classic snap such as
    # VS Code uses ~/.config/Code just like the deb.
    assert ".mozilla/firefox" not in offered(home, "firefox", "apt", copies(apt={"firefox"}, snap={"firefox"}))
    assert ".config/Code" not in offered(home, "code", "apt", copies(apt={"code"}, snap={"code"}))


def test_apt_and_snap_removal_skip_the_installed_flatpaks_folder(home):
    installed = copies(apt={"firefox"}, snap={"firefox"}, flatpak={"org.mozilla.firefox"})
    for pm in ("apt", "snap"):
        assert ".var/app/org.mozilla.firefox" not in offered(home, "firefox", pm, installed)


def test_flatpak_removal_offers_its_own_folder_but_not_the_snaps(home):
    installed = copies(snap={"firefox"}, flatpak={"org.mozilla.firefox"})
    got = offered(home, "org.mozilla.firefox", "flatpak", installed)
    assert ".var/app/org.mozilla.firefox" in got
    assert "snap/firefox" not in got
    assert ".mozilla/firefox" not in got


def test_snap_removal_offers_its_own_folder(home):
    got = offered(home, "firefox", "snap", copies(snap={"firefox"}))
    assert "snap/firefox" in got
    assert ".mozilla/firefox" in got        # no other copy left


def test_last_copy_gets_every_folder(home):
    got = offered(home, "firefox", "apt", copies(apt={"firefox"}))
    assert {"snap/firefox", ".mozilla/firefox"} <= got


def test_removed_deb_skips_the_installed_snaps_folder(home):
    # rc state: the deb is gone, but the snap is still installed.
    got = offered(home, "firefox", "apt-rc", copies(snap={"firefox"}))
    assert "snap/firefox" not in got


def test_residual_only_scan_skips_installed_snap_and_flatpak(home):
    got = offered(home, "firefox", None, copies(snap={"firefox"}, flatpak={"org.mozilla.firefox"}))
    assert "snap/firefox" not in got


def test_full_flow_does_not_delete_the_snap_profile(system, monkeypatch, capsys):
    # The bug as found: APT firefox installed next to the snap Firefox.
    home = system["home"]
    profile = mkdir(home, "snap/firefox")
    monkeypatch.setattr(pr, "_installed_copies", lambda: copies(apt={"firefox"}, snap={"firefox"}))
    deleted = []
    monkeypatch.setattr(pr, "delete_path_content", lambda p, delete_root=False: deleted.append(p) or True)
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("apt", "firefox"), ("snap", "firefox")])
    monkeypatch.setattr(pr, "ask_choice", lambda options: "1")
    rc.type_in(monkeypatch, "firefox", "all")  # pick every leftover offered
    rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert profile not in deleted
    assert (profile / "data").exists()
    out = capsys.readouterr().out
    assert "~/snap/firefox" in out and "still installed" in out


def test_installed_copies_reads_all_three_managers(monkeypatch):
    import subprocess

    outputs = {
        "dpkg-query": "ii  firefox\nrc  thunderbird\nii  libgl1:i386\n",
        "snap": "Name     Version  Rev   Tracking       Publisher  Notes\nfirefox  162.0-1  9322  latest/stable  mozilla**  -\n",
        "flatpak": "org.mozilla.firefox\n",
    }
    monkeypatch.setattr(subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(cmd, 0, outputs[cmd[0]], ""))
    assert pr._installed_copies() == copies(apt={"firefox", "libgl1"}, snap={"firefox"},
                                            flatpak={"org.mozilla.firefox"})


def test_no_snaps_message_is_not_a_snap(monkeypatch):
    import subprocess

    def fake(cmd, **k):
        if cmd[0] == "snap":
            return subprocess.CompletedProcess(cmd, 0, "No snaps are installed yet. Try 'snap install hello-world'.\n", "")
        raise FileNotFoundError(cmd[0])

    monkeypatch.setattr(subprocess, "run", fake)
    assert pr._installed_copies() == copies()


# Bug 5: a query that fails must not count as "nothing installed".
def failing(monkeypatch, broken, error):
    import subprocess

    ok = {
        "dpkg-query": "ii  firefox\n",
        "snap": "Name Version Rev Tracking Publisher Notes\nfirefox 162.0-1 9322 latest/stable mozilla** -\n",
        "flatpak": "",
    }

    def fake(cmd, **k):
        if cmd[0] == broken:
            if isinstance(error, int):
                return subprocess.CompletedProcess(cmd, error, "", "error: cannot communicate with server")
            raise error
        return subprocess.CompletedProcess(cmd, 0, ok[cmd[0]], "")

    monkeypatch.setattr(subprocess, "run", fake)


@pytest.mark.parametrize("broken, pm, error", [
    ("snap", "snap", 1),
    ("dpkg-query", "apt", __import__("subprocess").TimeoutExpired("dpkg-query", 15)),
    ("flatpak", "flatpak", PermissionError("flatpak")),
])
def test_failed_query_is_recorded(monkeypatch, broken, pm, error):
    failing(monkeypatch, broken, error)
    assert pr._installed_copies()["failed"] == {pm}


def test_missing_command_means_nothing_installed(monkeypatch):
    failing(monkeypatch, "flatpak", FileNotFoundError("flatpak"))
    got = pr._installed_copies()
    assert got["failed"] == set()
    assert got["flatpak"] == set()


def test_failed_snap_check_keeps_snap_and_shared_folders(home):
    installed = copies(apt={"firefox"}, failed={"snap"})
    kept = []
    got = {r["path"].relative_to(home).as_posix() for r in pr._collect_residuals("firefox", "apt", installed, kept)}
    assert "snap/firefox" not in got
    assert ".mozilla/firefox" not in got
    assert all("could not check" in why for _, why in kept)


def test_failed_flatpak_check_keeps_flatpak_folders(home):
    installed = copies(snap={"firefox"}, failed={"flatpak"})
    got = offered(home, "firefox", "snap", installed)
    assert ".var/app/org.mozilla.firefox" not in got
    assert "snap/firefox" in got  # the snap being removed: its own folder


def test_failed_check_of_the_removing_manager_does_not_hide_own_folder(home):
    # Removing a Flatpak while `flatpak list` failed: ~/.var/app/<id> is
    # still that app's own folder.
    installed = copies(failed={"flatpak"})
    assert ".var/app/org.mozilla.firefox" in offered(home, "org.mozilla.firefox", "flatpak", installed)


def test_screen_says_which_check_failed(system, monkeypatch, capsys):
    home = system["home"]
    profile = mkdir(home, "snap/firefox")
    monkeypatch.setattr(pr, "_installed_copies", lambda: copies(apt={"firefox"}, failed={"snap"}))
    deleted = []
    monkeypatch.setattr(pr, "delete_path_content", lambda p, delete_root=False: deleted.append(p) or True)
    monkeypatch.setattr(pr, "_search_packages", lambda q: [("apt", "firefox")])
    rc.type_in(monkeypatch, "firefox", "all")  # pick every leftover offered
    rc.answer_yes(monkeypatch)
    pr.remove_program_and_residuals()
    assert profile not in deleted
    out = capsys.readouterr().out
    assert "Could not check installed snaps" in out
