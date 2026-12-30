"""Large File Finder: what is scanned (it never deletes anything)."""
import os

import pytest

from modules import large_files as lf

MB = 1024 * 1024


def big(path, size=2 * MB):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.truncate(size)          # sparse: st_size is `size`, no real disk use
    return path


def scan(root, skip_names=frozenset(), skip_hidden=False):
    found, _, _ = lf._scan_large_files(root, MB, 0, set(skip_names), skip_hidden)
    return {p for p, _, _ in found}


def test_downloads_and_hidden_folders_are_scanned_by_default(tmp_path):
    files = {
        big(tmp_path / "Downloads" / "ubuntu.iso"),
        big(tmp_path / ".android" / "avd" / "Pixel.avd" / "userdata.img"),
        big(tmp_path / ".local" / "share" / "Steam" / "game.pak"),
        big(tmp_path / ".cache" / "model.bin"),
        big(tmp_path / "Videos" / "clip.mp4"),
    }
    assert scan(tmp_path) == files


def test_small_files_are_not_listed(tmp_path):
    big(tmp_path / "small.bin", MB // 2)
    assert scan(tmp_path) == set()


def test_named_folders_can_be_skipped(tmp_path):
    keep = big(tmp_path / "Videos" / "clip.mp4")
    big(tmp_path / "Downloads" / "ubuntu.iso")
    big(tmp_path / "code" / "node_modules" / "x.bin")
    assert scan(tmp_path, skip_names={"Downloads", "node_modules"}) == {keep}


def test_hidden_folders_can_be_skipped(tmp_path):
    keep = big(tmp_path / "Downloads" / "ubuntu.iso")
    big(tmp_path / ".android" / "avd" / "userdata.img")
    assert scan(tmp_path, skip_hidden=True) == {keep}


def test_symlinks_are_not_followed_or_listed(tmp_path):
    target = big(tmp_path / "real" / "data.bin")
    (tmp_path / "link.bin").symlink_to(target)
    (tmp_path / "linkdir").symlink_to(tmp_path / "real", target_is_directory=True)
    assert scan(tmp_path) == {target}


def test_other_filesystems_are_not_entered(tmp_path, monkeypatch):
    keep = big(tmp_path / "Videos" / "clip.mp4")
    big(tmp_path / "mnt" / "usb" / "backup.img")
    mount = str(tmp_path / "mnt" / "usb")
    real_lstat = os.lstat

    class OtherDev:
        def __init__(self, st):
            self._st = st
            self.st_dev = st.st_dev + 1

        def __getattr__(self, name):
            return getattr(self._st, name)

    def fake_lstat(path, *args, **kwargs):
        st = real_lstat(path, *args, **kwargs)
        return OtherDev(st) if str(path).startswith(mount) else st

    monkeypatch.setattr(lf.os, "lstat", fake_lstat)
    found, _, other_fs = lf._scan_large_files(tmp_path, MB, 0, set(), False)
    assert {p for p, _, _ in found} == {keep}
    assert other_fs == 1


@pytest.mark.parametrize("raw, names, hidden", [
    ("", set(), False),
    ("Downloads", {"Downloads"}, False),
    ("node_modules, .git ,venv", {"node_modules", ".git", "venv"}, False),
    ("hidden", set(), True),
    ("hidden, Downloads", {"Downloads"}, True),
])
def test_parse_skip(raw, names, hidden):
    assert lf._parse_skip(raw) == (names, hidden)


def test_parse_skip_rejects_paths():
    # Names only: "a/b" would never match a folder name, so say so.
    assert lf._parse_skip("Downloads/old") is None
