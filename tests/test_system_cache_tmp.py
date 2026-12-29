import os
import socket
import time
from pathlib import Path

import pytest

from core import state
from modules import system_cache as sc

DAY = 24 * 60 * 60


def make_file(path: Path, age_days: float = 30, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    t = time.time() - age_days * DAY
    os.utime(path, (t, t))
    return path


@pytest.fixture(autouse=True)
def ctimes(monkeypatch):
    """The kernel sets ctime to "now" whenever os.utime() runs, so tests
    cannot make it old for real. Mock lstat: ctime is the file's mtime,
    unless a test puts another value for its path in this dict."""
    overrides: dict[str, float] = {}
    real_lstat = os.lstat

    def fake_lstat(path, *args, **kwargs):
        st = real_lstat(path, *args, **kwargs)
        ctime = overrides.get(str(path), st.st_mtime)
        return os.stat_result((
            st.st_mode, st.st_ino, st.st_dev, st.st_nlink, st.st_uid,
            st.st_gid, st.st_size, int(st.st_atime), int(st.st_mtime), int(ctime),
        ))

    monkeypatch.setattr(os, "lstat", fake_lstat)
    return overrides


@pytest.fixture
def no_open_files(monkeypatch):
    monkeypatch.setattr(sc, "_open_paths", lambda root: set())


def stale(root):
    files, _ = sc._find_stale_tmp_files(root)
    return set(files)


def test_old_regular_file_is_stale_new_one_is_not(tmp_path, no_open_files):
    old = make_file(tmp_path / "old.txt", age_days=30)
    new = make_file(tmp_path / "new.txt", age_days=1)
    found = stale(tmp_path)
    assert old in found
    assert new not in found


def test_recently_read_file_is_not_stale(tmp_path, no_open_files):
    f = make_file(tmp_path / "read.txt", age_days=30)
    os.utime(f, (time.time(), time.time() - 30 * DAY))  # atime now
    assert f not in stale(tmp_path)


def test_recently_changed_file_is_not_stale(tmp_path, no_open_files, ctimes):
    # Like systemd-tmpfiles, a recent ctime (e.g. chmod, rename) keeps the file.
    f = make_file(tmp_path / "chmodded.txt", age_days=30)
    ctimes[str(f)] = time.time()
    assert f not in stale(tmp_path)


def test_sockets_and_fifos_are_skipped(tmp_path, no_open_files):
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    sock_path = tmp_path / "s.sock"
    s = socket.socket(socket.AF_UNIX)
    s.bind(str(sock_path))
    try:
        old = time.time() - 30 * DAY
        os.utime(fifo, (old, old))
        found = stale(tmp_path)
    finally:
        s.close()
    assert fifo not in found
    assert sock_path not in found


@pytest.mark.parametrize("name", [
    ".X11-unix/X0", ".ICE-unix/123", ".XIM-unix/x", ".font-unix/fs7100",
    "systemd-private-abc-chrony.service-xyz/tmp/data",
    "snap-private-tmp/snap.firefox/tmp/file",
    "ssh-XXXXabcd/agent.1234", "tmux-1000/default",
    ".X0-lock", "krb5cc_1000", "dbus-abc/file",
])
def test_session_and_service_entries_are_skipped(tmp_path, no_open_files, name):
    f = make_file(tmp_path / name, age_days=30)
    assert f not in stale(tmp_path)


def test_lock_and_pid_files_are_skipped_anywhere(tmp_path, no_open_files):
    lock = make_file(tmp_path / "app" / "run.lock", age_days=30)
    pid = make_file(tmp_path / "app" / "server.pid", age_days=30)
    found = stale(tmp_path)
    assert lock not in found
    assert pid not in found


def test_open_files_are_skipped(tmp_path, monkeypatch):
    held = make_file(tmp_path / "held.log", age_days=30)
    free = make_file(tmp_path / "free.log", age_days=30)
    monkeypatch.setattr(sc, "_open_paths", lambda root: {str(held)})
    found = stale(tmp_path)
    assert held not in found
    assert free in found


def test_nothing_is_stale_when_open_files_cannot_be_checked(tmp_path, monkeypatch):
    make_file(tmp_path / "old.txt", age_days=30)
    monkeypatch.setattr(sc, "_open_paths", lambda root: None)
    assert stale(tmp_path) == set()


def test_symlinks_are_not_followed_or_deleted(tmp_path, no_open_files):
    outside = tmp_path / "outside"
    target = make_file(outside / "important.txt", age_days=30)
    root = tmp_path / "tmp"
    root.mkdir()
    (root / "link_dir").symlink_to(outside, target_is_directory=True)
    (root / "link_file").symlink_to(target)
    assert stale(root) == set()


def test_directories_are_never_returned(tmp_path, no_open_files):
    d = tmp_path / "olddir"
    d.mkdir()
    old = time.time() - 30 * DAY
    os.utime(d, (old, old))
    assert stale(tmp_path) == set()


def test_proc_scan_finds_files_this_process_holds_open(tmp_path):
    f = make_file(tmp_path / "mine.txt", age_days=30)
    with open(f):
        paths, _ = sc._scan_proc_open_paths(tmp_path)
    assert str(f) in paths


def test_falls_back_to_lsof_when_some_processes_are_hidden(tmp_path, monkeypatch):
    monkeypatch.setattr(sc, "_scan_proc_open_paths", lambda root: (set(), True))
    monkeypatch.setattr(sc, "_open_paths_lsof", lambda root: {"/tmp/x"})
    assert sc._open_paths(tmp_path) == {"/tmp/x"}


def test_unknown_when_lsof_fails(tmp_path, monkeypatch):
    import subprocess as sp
    monkeypatch.setattr(sp, "run", lambda *a, **k: sp.CompletedProcess(a[0], 1, "", "sudo: a password is required"))
    assert sc._open_paths_lsof(tmp_path) is None


def test_system_cache_deletes_only_stale_tmp_files(monkeypatch):
    """The sweeper must never hand /tmp itself to delete_path_content."""
    stale_files = [Path("/tmp/old-a.txt"), Path("/tmp/old-b.txt")]
    deleted, scanned = [], []

    def fake_scan(targets):
        scanned.extend(t["path"] for t in targets)
        for t in targets:
            t.update({"exists": False, "size_bytes": 0, "size_fmt": "0 B"})
        return targets

    monkeypatch.setattr(state, "HAS_SUDO_PERM", True)
    monkeypatch.setattr(sc, "scan_described_paths", fake_scan)
    monkeypatch.setattr(sc, "_find_dead_logs", lambda root: ([], 0))
    monkeypatch.setattr(sc, "_find_stale_tmp_files", lambda root: (stale_files, 2048))
    monkeypatch.setattr(sc, "_tmp_file_still_stale", lambda p: True)
    monkeypatch.setattr(sc, "_run", lambda cmd, use_sudo=False: True)
    monkeypatch.setattr(sc, "delete_path_content", lambda p, delete_root=False: deleted.append(p) or True)
    monkeypatch.setattr(sc, "ask_yes_no", lambda *a, **k: True)
    monkeypatch.setattr(sc, "wait_for_enter", lambda: None)

    sc.manage_system_cache()

    assert "/tmp" not in scanned
    assert deleted == stale_files


def test_recheck_passes_for_file_still_old_and_closed(tmp_path, no_open_files):
    f = make_file(tmp_path / "old.txt", age_days=30)
    assert sc._tmp_file_still_stale(f) is True


def test_recheck_fails_for_file_opened_after_scan(tmp_path, monkeypatch):
    f = make_file(tmp_path / "old.txt", age_days=30)
    monkeypatch.setattr(sc, "_open_paths", lambda root: {str(f)})
    assert sc._tmp_file_still_stale(f) is False


def test_recheck_fails_when_open_files_cannot_be_checked(tmp_path, monkeypatch):
    f = make_file(tmp_path / "old.txt", age_days=30)
    monkeypatch.setattr(sc, "_open_paths", lambda root: None)
    assert sc._tmp_file_still_stale(f) is False


def test_recheck_fails_for_file_modified_after_scan(tmp_path, no_open_files):
    f = make_file(tmp_path / "old.txt", age_days=30)
    f.write_text("new data")
    assert sc._tmp_file_still_stale(f) is False


def test_recheck_fails_for_file_replaced_by_symlink(tmp_path, no_open_files):
    target = make_file(tmp_path / "target.txt", age_days=30)
    f = tmp_path / "old.txt"
    f.symlink_to(target)
    assert sc._tmp_file_still_stale(f) is False


def test_recheck_fails_for_file_already_gone(tmp_path, no_open_files):
    assert sc._tmp_file_still_stale(tmp_path / "missing.txt") is False


def test_system_cache_rechecks_each_tmp_file_before_deleting(monkeypatch):
    a, b = Path("/tmp/old-a.txt"), Path("/tmp/old-b.txt")
    deleted, checked = [], []

    def fake_scan(targets):
        for t in targets:
            t.update({"exists": False, "size_bytes": 0, "size_fmt": "0 B"})
        return targets

    def fake_recheck(p):
        checked.append(p)
        return p != a  # a was opened after the scan

    monkeypatch.setattr(state, "HAS_SUDO_PERM", True)
    monkeypatch.setattr(sc, "scan_described_paths", fake_scan)
    monkeypatch.setattr(sc, "_find_dead_logs", lambda root: ([], 0))
    monkeypatch.setattr(sc, "_find_stale_tmp_files", lambda root: ([a, b], 2048))
    monkeypatch.setattr(sc, "_tmp_file_still_stale", fake_recheck)
    monkeypatch.setattr(sc, "_run", lambda cmd, use_sudo=False: True)
    monkeypatch.setattr(sc, "delete_path_content", lambda p, delete_root=False: deleted.append(p) or True)
    monkeypatch.setattr(sc, "ask_yes_no", lambda *a, **k: True)
    monkeypatch.setattr(sc, "wait_for_enter", lambda: None)

    sc.manage_system_cache()

    assert checked == [a, b]
    assert deleted == [b]
