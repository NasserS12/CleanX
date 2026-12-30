"""_find_dead_logs(): which files in /var/log count as old rotated logs.

Layout of /var/log/installer from Ubuntu 26.04: the installer writes
<name>.log.<PID> and points <name>.log at it. Those files are the only
copy of the install logs, not rotated versions."""
from core import fs_utils


def write(path, text="log line\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def found(root):
    return set(fs_utils._find_dead_logs(root)[0])


def test_rotated_logs_are_found(tmp_path):
    write(tmp_path / "syslog")
    expected = {
        write(tmp_path / "syslog.1"),
        write(tmp_path / "syslog.2.gz"),
        write(tmp_path / "apt" / "history.log.1.gz"),
        write(tmp_path / "Xorg.0.log.old"),
    }
    assert found(tmp_path) == expected


def test_installer_logs_are_never_listed(tmp_path):
    inst = tmp_path / "installer"
    for name, pid in [("subiquity-server-debug.log", 3329), ("subiquity-server-info.log", 3329),
                      ("ubuntu_bootstrap.log", 4949)]:
        target = write(inst / f"{name}.{pid}")
        (inst / name).symlink_to(target.name)
    write(inst / "curtin-install" / "subiquity-partitioning.conf.1")
    write(inst / "old-media-info.gz")
    assert found(tmp_path) == set()


def test_file_a_symlink_points_to_is_kept(tmp_path):
    # Same <name>.log -> <name>.log.<pid> pattern outside the installer
    # folder, with a relative and an absolute link.
    write(tmp_path / "myapp" / "server.log.812")
    (tmp_path / "myapp" / "server.log").symlink_to("server.log.812")
    write(tmp_path / "other" / "worker.log.77")
    (tmp_path / "worker-current.log").symlink_to(tmp_path / "other" / "worker.log.77")
    rotated = write(tmp_path / "myapp" / "server.log.811")
    assert found(tmp_path) == {rotated}


def test_symlinks_themselves_are_not_listed(tmp_path):
    target = write(tmp_path / "real.log")
    (tmp_path / "link.log.1").symlink_to(target)
    assert found(tmp_path) == set()


def test_size_counts_only_listed_files(tmp_path):
    write(tmp_path / "syslog.1", "x" * 10)
    write(tmp_path / "installer" / "ubuntu_bootstrap.log.4949", "x" * 1000)
    assert fs_utils._find_dead_logs(tmp_path)[1] == 10
