"""Leftover folders match the program's name exactly (case ignored) or
an alias, never a longer name that only contains it. Protected folders
are never offered. The user picks which ones go, sees the chosen paths,
and confirms; the confirmation defaults to No."""
import pytest

from core import state
from modules import program_removal as pr
from tests import test_program_removal_rc as rc

system = rc.system  # reuse the fake package managers fixture


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(pr, "get_user_home", lambda: tmp_path)
    monkeypatch.setattr("core.fs_utils.get_user_home", lambda: tmp_path)
    return tmp_path


def mk(home, *rel):
    out = []
    for r in rel:
        p = home / r
        p.mkdir(parents=True, exist_ok=True)
        (p / "data").write_text("x")
        out.append(p)
    return out


def found(pkg, pm="apt", kept=None):
    return {r["path"] for r in pr._collect_residuals(pkg, pm=pm, kept=kept)}


# --- matching -------------------------------------------------------------

@pytest.mark.parametrize("pkg, own, other", [
    ("code", ".config/code", ".config/claude-code"),
    ("micro", ".config/micro", ".config/xyz-micro"),
    ("chromium", ".config/chromium", ".config/ungoogled-chromium"),
    ("vlc", ".config/vlc", ".config/vlc-extra"),
    ("bar", ".config/bar", ".config/foo-bar"),
    ("vlc", ".cache/vlc", ".cache/my vlc"),
    ("vlc", ".local/share/vlc", ".local/share/vlc.old"),
])
def test_only_the_exact_name_matches(home, pkg, own, other):
    own_p, other_p = mk(home, own, other)
    paths = found(pkg)
    assert own_p in paths
    assert other_p not in paths


@pytest.mark.parametrize("rel", [".config/VLC", ".local/share/Vlc", ".cache/VLC", ".VLC", ".VLCrc"])
def test_case_is_ignored(home, rel):
    p, = mk(home, rel)
    assert p in found("vlc")


def test_aliases_still_match(home):
    profile, code_cfg, vscode = mk(home, ".mozilla/firefox", ".config/Code", ".vscode")
    assert profile in found("firefox")
    assert {code_cfg, vscode} <= found("code")


@pytest.mark.parametrize("name, rel", [
    ("config", ".config"), ("local", ".local"), ("cache", ".cache"), ("var", ".var"),
    ("ssh", ".ssh"), ("gnupg", ".gnupg"), ("aws", ".aws"), ("docker", ".docker"),
    ("kube", ".kube"), ("pki", ".pki"), ("password-store", ".password-store"),
    ("keyrings", ".local/share/keyrings"),
])
def test_protected_folders_are_never_offered(home, name, rel):
    p, = mk(home, rel)
    kept = []
    assert p not in found(name, pm=None, kept=kept)
    assert any(k == p and "protected" in why for k, why in kept)


def test_a_snap_named_like_a_top_folder_is_not_offered(home):
    # ~/snap itself for a program called "snap"; ~/snap/<name> is fine.
    top, own = mk(home, "snap", "snap/htop")
    assert top not in found("snap", pm=None)
    assert own in found("htop", pm="snap")


# --- the screen -----------------------------------------------------------

@pytest.fixture
def leftovers(system, monkeypatch):
    """A residual-only scan for "vivaldi" with three leftovers; records
    every delete and every yes/no question."""
    home = system["home"]
    monkeypatch.setattr("core.fs_utils.get_user_home", lambda: home)
    paths = mk(home, ".config/vivaldi", ".cache/vivaldi", ".local/share/vivaldi")
    deleted, asked = [], []
    monkeypatch.setattr(pr, "delete_path_content", lambda p, delete_root=False: deleted.append(p) or True)
    real_ask = pr.ask_yes_no

    def ask(prompt, default_no=True):
        asked.append((prompt, default_no))
        return real_ask(prompt, default_no)

    monkeypatch.setattr(pr, "ask_yes_no", ask)
    return {"paths": sorted(paths), "deleted": deleted, "asked": asked, "home": home}


def test_the_user_picks_which_folders_go(leftovers, monkeypatch, capsys):
    # Name, "scan home?" y, pick 2, confirm y.
    rc.type_in(monkeypatch, "vivaldi", "y", "2", "y")
    pr.remove_program_and_residuals()
    assert len(leftovers["deleted"]) == 1
    out = capsys.readouterr().out
    second = [r["path"] for r in pr._collect_residuals("vivaldi")][1]
    assert leftovers["deleted"] == [second]
    # The confirmation shows the chosen path in full, and the count.
    tail = out[out.index("1 chosen"):]
    assert str(second) in tail


def test_the_confirmation_defaults_to_no(leftovers, monkeypatch):
    rc.type_in(monkeypatch, "vivaldi", "y", "all", "")
    pr.remove_program_and_residuals()
    assert leftovers["deleted"] == []
    prompt, default_no = leftovers["asked"][-1]
    assert default_no is True
    assert "for good" in prompt and "3" in prompt


def test_saying_no_at_the_confirmation_deletes_nothing(leftovers, monkeypatch, capsys):
    rc.type_in(monkeypatch, "vivaldi", "y", "1 3", "n")
    pr.remove_program_and_residuals()
    assert leftovers["deleted"] == []
    assert "preserved" in capsys.readouterr().out


def test_picking_nothing_asks_nothing_more(leftovers, monkeypatch, capsys):
    rc.type_in(monkeypatch, "vivaldi", "y", "")
    pr.remove_program_and_residuals()
    assert leftovers["deleted"] == []
    assert len(leftovers["asked"]) == 1  # only "scan your home folder?"
    assert "preserved" in capsys.readouterr().out


def test_all_then_yes_deletes_every_chosen_folder(leftovers, monkeypatch):
    rc.type_in(monkeypatch, "vivaldi", "y", "all", "y")
    pr.remove_program_and_residuals()
    assert sorted(leftovers["deleted"]) == leftovers["paths"]


def test_dry_run_question_starts_with_simulate(leftovers, monkeypatch):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    rc.type_in(monkeypatch, "vivaldi", "y", "all", "y")
    pr.remove_program_and_residuals()
    prompt, default_no = leftovers["asked"][-1]
    assert "Simulate" in prompt and default_no is True


def test_after_a_package_removal_the_user_still_picks(system, monkeypatch, capsys):
    home = system["home"]
    monkeypatch.setattr("core.fs_utils.get_user_home", lambda: home)
    keep, go = mk(home, ".config/vlc", ".cache/vlc")
    deleted = []
    monkeypatch.setattr(pr, "delete_path_content", lambda p, delete_root=False: deleted.append(p) or True)
    order = [r["path"] for r in pr._collect_residuals("vlc", pm="apt")]
    pick = str(order.index(go) + 1)
    # Name, remove vlc? y, pick one, confirm y.
    rc.type_in(monkeypatch, "vlc", "y", pick, "y")
    pr.remove_program_and_residuals()
    assert system["run"] == [["apt-get", "purge", "--autoremove", "-y", "vlc"]]
    assert deleted == [go]
    assert (keep / "data").exists()


def test_protected_folders_are_named_as_protected_on_screen(system, monkeypatch, capsys):
    home = system["home"]
    monkeypatch.setattr("core.fs_utils.get_user_home", lambda: home)
    mk(home, ".gnupg", ".config/gnupg")
    monkeypatch.setattr(pr, "_search_packages", lambda q: [])
    rc.type_in(monkeypatch, "gnupg", "y", "")
    pr.remove_program_and_residuals()
    out = capsys.readouterr().out
    assert "~/.gnupg  (protected, never deleted)" in out
    assert "protected folder(s)" in out
    assert "another installed copy" not in out
