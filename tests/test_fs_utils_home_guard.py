"""delete_path_content() never deletes the top-level home folders
themselves, nor a secret folder or anything in it, in either mode."""
import pytest

from core import fs_utils, state
from core.fs_utils import delete_path_content

TOP = [".config", ".local", ".local/share", ".cache", "snap", ".var"]
SECRET = [".ssh", ".gnupg", ".pki", ".password-store", ".local/share/keyrings",
          ".aws", ".kube", ".docker"]


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setattr(fs_utils, "get_user_home", lambda: h)
    monkeypatch.setattr(fs_utils, "check_sudo_status", lambda: False)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    return h


def filled(home, rel):
    d = home / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / "data").write_text("keep")
    return d


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("rel", TOP + SECRET)
def test_the_folder_itself_is_blocked(home, monkeypatch, capsys, rel, dry_run):
    monkeypatch.setattr(state, "IS_DRY_RUN", dry_run)
    d = filled(home, rel)
    assert delete_path_content(d, delete_root=True) is False
    assert (d / "data").exists()
    out = capsys.readouterr().out
    assert "[BLOCKED]" in out
    assert "Would delete" not in out  # the guard runs before Dry Run


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("rel", SECRET)
def test_nothing_inside_a_secret_folder_is_deleted(home, monkeypatch, capsys, rel, dry_run):
    monkeypatch.setattr(state, "IS_DRY_RUN", dry_run)
    d = filled(home, rel)
    sub = d / "sub"
    sub.mkdir()
    (sub / "key").write_text("secret")
    assert delete_path_content(d / "data") is False
    assert delete_path_content(sub, delete_root=True) is False
    assert delete_path_content(d) is False  # children only
    assert (d / "data").exists() and (sub / "key").exists()
    out = capsys.readouterr().out
    assert "[BLOCKED]" in out and "Would delete" not in out


@pytest.mark.parametrize("rel", [".config", ".local/share", ".cache", "snap", ".var"])
def test_what_is_inside_a_top_folder_can_still_go(home, rel):
    d = filled(home, rel)
    app = filled(home, f"{rel}/someapp")
    assert delete_path_content(app, delete_root=True) is True
    assert not app.exists()
    assert delete_path_content(d) is True  # children of ~/.cache etc.
    assert d.exists() and list(d.iterdir()) == []


def test_similar_names_are_not_blocked(home):
    for rel in [".sshfoo", ".config/ssh", ".cache/gnupg", ".local/share/keyrings-old"]:
        d = filled(home, rel)
        assert delete_path_content(d, delete_root=True) is True, rel
        assert not d.exists()


def test_a_link_named_like_a_secret_folder_is_blocked(home, tmp_path):
    elsewhere = filled(tmp_path, "dotfiles/ssh")
    link = home / ".ssh"
    link.symlink_to(elsewhere)
    assert delete_path_content(link, delete_root=True) is False
    assert link.is_symlink()
    assert delete_path_content(link / "data") is False
    assert (elsewhere / "data").exists()


def test_a_link_to_a_top_folder_is_blocked(home, tmp_path):
    elsewhere = filled(tmp_path, "data/config")
    (home / ".config").symlink_to(elsewhere)
    assert delete_path_content(home / ".config", delete_root=True) is False
    assert (home / ".config").is_symlink()


def test_a_secret_folder_reached_through_a_link_is_blocked(home):
    ssh = filled(home, ".ssh")
    filled(home, ".cache")
    (home / ".cache" / "way-in").symlink_to(ssh)
    assert delete_path_content(home / ".cache" / "way-in" / "data") is False
    assert (ssh / "data").exists()


def test_a_link_in_a_cache_that_points_to_a_secret_is_only_a_link(home):
    ssh = filled(home, ".ssh")
    filled(home, ".cache")
    link = home / ".cache" / "way-in"
    link.symlink_to(ssh)
    assert delete_path_content(link) is True
    assert not link.is_symlink()
    assert (ssh / "data").exists()


def test_the_path_is_shown_in_the_blocked_line(home, capsys):
    d = filled(home, ".gnupg")
    delete_path_content(d, delete_root=True)
    out = capsys.readouterr().out
    assert "[BLOCKED]" in out and str(d) in out
