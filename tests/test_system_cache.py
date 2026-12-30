from core import state
from modules import system_cache as sc


def run_sweeper(monkeypatch):
    commands = []

    def fake_scan(targets):
        for t in targets:
            exists = t["path"] == "/var/cache/apt/archives"
            t.update({"exists": exists, "size_bytes": 4096 if exists else 0,
                      "size_fmt": "4.00 KB" if exists else "0 B"})
        return targets

    monkeypatch.setattr(state, "HAS_SUDO_PERM", True)
    monkeypatch.setattr(sc, "scan_described_paths", fake_scan)
    monkeypatch.setattr(sc, "_find_dead_logs", lambda root: ([], 0))
    monkeypatch.setattr(sc, "_find_stale_tmp_files", lambda root: ([], 0))
    monkeypatch.setattr(sc, "_run", lambda cmd, use_sudo=False: commands.append(cmd) or True)
    monkeypatch.setattr(sc, "delete_path_content", lambda p, delete_root=False: True)
    monkeypatch.setattr(sc, "ask_yes_no", lambda *a, **k: True)
    monkeypatch.setattr(sc, "wait_for_enter", lambda: None)
    sc.manage_system_cache()
    return commands


def test_does_not_remove_packages(monkeypatch):
    commands = run_sweeper(monkeypatch)
    assert not any("autoremove" in c or "remove" in c or "purge" in c for c in commands)


def test_still_cleans_apt_archives(monkeypatch):
    commands = run_sweeper(monkeypatch)
    assert ["apt-get", "clean"] in commands


def test_archived_logs_description_names_numbered_files(monkeypatch, capsys):
    # The finder also lists syslog.1 and dmesg.0; the old text said only
    # ".gz and .old".
    run_sweeper(monkeypatch)
    out = capsys.readouterr().out
    assert "Archived System Logs" in out
    assert "(.gz and .old)" not in out
    assert ".1" in out
