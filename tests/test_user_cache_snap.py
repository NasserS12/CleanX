"""Browser caches for both deb and snap installs.

A snap app's XDG_CACHE_HOME is ~/snap/<app>/common/.cache (checked
with `snap run --shell firefox` on Ubuntu 26.04), so the snap browsers
keep their caches under that folder, not under ~/.cache.
"""
import pytest

from core import state
from modules import user_cache as uc

CACHES = [
    ".cache/mozilla/firefox",                                # Firefox deb
    "snap/firefox/common/.cache/mozilla/firefox",            # Firefox snap
    ".cache/BraveSoftware/Brave-Browser",                    # Brave deb
    "snap/brave/common/.cache/BraveSoftware/Brave-Browser",  # Brave snap
]


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(uc, "get_user_home", lambda: tmp_path)
    monkeypatch.setattr("core.fs_utils.check_sudo_status", lambda: False)
    monkeypatch.setattr(uc, "wait_for_enter", lambda: None)
    monkeypatch.setattr(uc, "ask_yes_no", lambda p, default_no=True: "Wipe" in p or "Simulate profile" in p)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    return tmp_path


def make(home, rel, name="entry"):
    d = home / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("x" * 100)
    return d


def test_listed_paths_cover_deb_and_snap_browsers(home):
    paths = {t["path"] for t in uc._cache_targets(home)}
    for rel in CACHES:
        assert str(home / rel) in paths


def test_nonexistent_shared_snap_cache_is_gone(home):
    paths = {t["path"] for t in uc._cache_targets(home)}
    assert str(home / "snap/common/.cache") not in paths


@pytest.mark.parametrize("rel", CACHES)
def test_browser_cache_is_emptied_in_either_layout(home, rel):
    d = make(home, rel, "d4ekb41h.default")
    uc.manage_user_cache()
    assert d.is_dir()            # the folder itself stays
    assert list(d.iterdir()) == []


def test_snap_profile_and_runtime_files_are_kept(home):
    make(home, "snap/firefox/common/.cache/mozilla/firefox")
    profile = make(home, "snap/firefox/common/.mozilla/firefox", "prefs.js")
    runtime = make(home, "snap/firefox/common/.cache/gio-modules", "giomodule.cache")
    brave_profile = make(home, "snap/brave/723/.config/BraveSoftware/Brave-Browser", "Preferences")
    uc.manage_user_cache()
    assert (profile / "prefs.js").exists()
    assert (runtime / "giomodule.cache").exists()
    assert (brave_profile / "Preferences").exists()


def test_snap_cache_dry_run_deletes_nothing(home, monkeypatch):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    d = make(home, "snap/brave/common/.cache/BraveSoftware/Brave-Browser", "Default")
    uc.manage_user_cache()
    assert (d / "Default").exists()
