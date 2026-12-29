"""Broken symlinks in the home folder: listed, never deleted by default,
and deleted only when picked one by one (or with "all")."""
import pytest

from core import state
from modules import user_cache as uc
from ui import terminal


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(uc, "get_user_home", lambda: tmp_path)
    monkeypatch.setattr("core.fs_utils.check_sudo_status", lambda: False)
    monkeypatch.setattr(uc, "wait_for_enter", lambda: None)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    (tmp_path / ".npm").mkdir()
    (tmp_path / ".npm" / "cache.bin").write_text("cache")
    proj = tmp_path / "projects" / "app"
    proj.mkdir(parents=True)
    links = []
    for name in ("a_link", "b_link", "c_link"):
        link = proj / name
        link.symlink_to(tmp_path / "gone" / name)
        links.append(link)
    return tmp_path, links


def run(monkeypatch, cache=True, pick=""):
    """Answer the yes/no prompts with `cache`, the link picker with `pick`."""
    asked = []
    monkeypatch.setattr(uc, "ask_yes_no", lambda p, default_no=True: asked.append(p) or cache)
    monkeypatch.setattr(terminal, "_flush_stdin", lambda: None)
    answers = iter([pick])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers, ""))
    uc.manage_user_cache()
    return asked


def test_label_no_longer_says_system(home, monkeypatch, capsys):
    run(monkeypatch)
    out = capsys.readouterr().out
    assert "Broken System Symlinks" not in out
    assert "Broken Symlinks in Home Folder" in out


def test_wiping_caches_keeps_broken_links(home, monkeypatch):
    tmp, links = home
    run(monkeypatch, cache=True, pick="")
    assert not (tmp / ".npm" / "cache.bin").exists()
    assert all(link.is_symlink() for link in links)


def test_each_link_is_listed_with_its_target(home, monkeypatch, capsys):
    tmp, links = home
    run(monkeypatch, cache=False)
    out = capsys.readouterr().out
    for link in links:
        assert f"~/projects/app/{link.name}" in out
        assert str(tmp / "gone" / link.name) in out


def test_only_the_picked_links_are_deleted(home, monkeypatch):
    _, links = home
    run(monkeypatch, cache=False, pick="1 3")
    assert [link.is_symlink() for link in links] == [False, True, False]


def test_all_deletes_every_link(home, monkeypatch):
    _, links = home
    run(monkeypatch, cache=False, pick="all")
    assert not any(link.is_symlink() for link in links)


def test_dry_run_keeps_picked_links(home, monkeypatch):
    _, links = home
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    run(monkeypatch, cache=False, pick="all")
    assert all(link.is_symlink() for link in links)


def test_link_repaired_since_the_scan_is_kept(home, monkeypatch):
    tmp, links = home
    real_input = iter(["1"])

    def pick_after_repair(prompt=""):
        (tmp / "gone").mkdir()
        (tmp / "gone" / "a_link").write_text("back")   # target exists again
        return next(real_input, "")

    monkeypatch.setattr(uc, "ask_yes_no", lambda p, default_no=True: False)
    monkeypatch.setattr(terminal, "_flush_stdin", lambda: None)
    monkeypatch.setattr("builtins.input", pick_after_repair)
    uc.manage_user_cache()
    assert links[0].is_symlink()


def test_only_links_found_still_offers_the_picker(home, monkeypatch):
    tmp, links = home
    (tmp / ".npm" / "cache.bin").unlink()
    asked = run(monkeypatch, cache=True, pick="2")
    assert not any("Wipe" in p for p in asked)   # no cache to wipe
    assert [link.is_symlink() for link in links] == [True, False, True]


@pytest.mark.parametrize("raw, expected", [
    ("", []),
    ("none", []),
    ("all", [0, 1, 2, 3]),
    ("a", [0, 1, 2, 3]),
    ("1 3", [0, 2]),
    ("1,3", [0, 2]),
    ("2-4", [1, 2, 3]),
    ("3 1 3", [0, 2]),
])
def test_parse_selection(raw, expected):
    assert terminal.parse_selection(raw, 4) == expected


@pytest.mark.parametrize("raw", ["0", "5", "x", "2-", "4-2", "1 two"])
def test_parse_selection_rejects_bad_input(raw):
    assert terminal.parse_selection(raw, 4) is None


def test_snapd_links_are_never_offered(home, monkeypatch, capsys):
    # Real layout from Ubuntu 26.04: ~/snap/<app>/current points at a
    # revision and <rev>/.themes into /snap/...; both look broken
    # outside the snap but are managed by snapd.
    tmp, links = home
    app = tmp / "snap" / "proton-vpn"
    (app / "18").mkdir(parents=True)
    (app / "current").symlink_to("11")
    (app / "18" / ".themes").symlink_to("/snap/proton-vpn/11/data-dir/themes")
    run(monkeypatch, cache=False, pick="all")
    assert (app / "current").is_symlink()
    assert (app / "18" / ".themes").is_symlink()
    assert "proton-vpn" not in capsys.readouterr().out
    assert not any(link.is_symlink() for link in links)
