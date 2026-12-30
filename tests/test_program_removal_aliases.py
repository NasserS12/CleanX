from itertools import combinations
from pathlib import PurePosixPath

import pytest

from modules.program_removal import _PKG_ALIASES, _collect_residuals

# Parent folders that hold data of several programs from one vendor.
# An alias may point inside one (e.g. "mozilla/firefox"), never at it.
SHARED_PARENTS = {
    "google", "Google", "mozilla", "Mozilla", "BraveSoftware",
    "JetBrains", "Microsoft", "kde", "KDE", "flatpak", "snap",
}


def found(home, pkg):
    return {r["path"] for r in _collect_residuals(pkg)}


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr("modules.program_removal.get_user_home", lambda: tmp_path)
    return tmp_path


@pytest.mark.parametrize("pkg", sorted(_PKG_ALIASES))
def test_no_alias_is_a_shared_parent_folder(pkg):
    for alias in _PKG_ALIASES[pkg]:
        assert alias not in SHARED_PARENTS, f"{pkg}: alias {alias!r} is shared by several programs"


def test_no_alias_contains_another_programs_alias():
    programs = {tuple(v) for v in _PKG_ALIASES.values()}  # brave/brave-browser share one list
    for a_list, b_list in combinations(programs, 2):
        for a in a_list:
            for b in b_list:
                pa, pb = PurePosixPath(a), PurePosixPath(b)
                assert pa != pb and pa not in pb.parents and pb not in pa.parents, (
                    f"{a!r} and {b!r} belong to different programs but overlap"
                )


def test_chrome_does_not_touch_android_studio(home):
    # Real layout from a user's machine: ~/.config/Google holds only
    # Android Studio; Chrome lives in ~/.config/google-chrome.
    studio = home / ".config" / "Google" / "AndroidStudio2026.2.1"
    studio.mkdir(parents=True)
    chrome = home / ".config" / "google-chrome"
    chrome.mkdir(parents=True)

    paths = found(home, "google-chrome")
    assert chrome in paths
    assert home / ".config" / "Google" not in paths
    assert not any(studio == p or p in studio.parents for p in paths if p != home)


def test_thunderbird_does_not_touch_firefox_profile(home):
    (home / ".mozilla" / "firefox").mkdir(parents=True)
    tb = home / ".thunderbird"
    tb.mkdir()

    paths = found(home, "thunderbird")
    assert tb in paths
    assert home / ".mozilla" not in paths
    assert home / ".mozilla" / "firefox" not in paths


def test_firefox_removes_only_its_own_mozilla_subfolders(home):
    profile = home / ".mozilla" / "firefox"
    profile.mkdir(parents=True)
    (home / ".mozilla" / "native-messaging-hosts").mkdir()
    cache = home / ".cache" / "mozilla" / "firefox"
    cache.mkdir(parents=True)

    paths = found(home, "firefox")
    assert profile in paths
    assert cache in paths
    assert home / ".mozilla" not in paths
    assert home / ".cache" / "mozilla" not in paths


def test_brave_does_not_touch_other_brave_channels(home):
    stable = home / ".config" / "BraveSoftware" / "Brave-Browser"
    stable.mkdir(parents=True)
    beta = home / ".config" / "BraveSoftware" / "Brave-Browser-Beta"
    beta.mkdir()

    paths = found(home, "brave-browser")
    assert stable in paths
    assert home / ".config" / "BraveSoftware" not in paths
    assert beta not in paths
