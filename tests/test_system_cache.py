import pytest

from core import state
from modules import system_cache as sc


def run_sweeper(monkeypatch, answer=True, asked=None):
    commands = []
    asked = [] if asked is None else asked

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
    monkeypatch.setattr(sc, "ask_yes_no", lambda p, default_no=True: asked.append(p) or answer)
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


@pytest.mark.parametrize("dry_run, question", [
    (False, "Delete all the cache files listed above?"),
    (True, "Simulate deleting all the cache files listed above?"),
])
def test_final_question_uses_plain_words(monkeypatch, capsys, dry_run, question):
    asked = []
    monkeypatch.setattr(state, "IS_DRY_RUN", dry_run)
    run_sweeper(monkeypatch, asked=asked)
    assert any(question in p for p in asked)
    assert not any("systemic" in p for p in asked)


def test_abort_message_uses_plain_words(monkeypatch, capsys):
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    run_sweeper(monkeypatch, answer=False)
    out = capsys.readouterr().out
    assert "Aborted: Nothing was deleted." in out
    assert "systemic" not in out



HINT = "Turn on Dry Run [9] to see every file that will be deleted."


def test_real_mode_points_to_dry_run_before_asking(monkeypatch, capsys):
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    run_sweeper(monkeypatch, answer=False)
    out = capsys.readouterr().out
    assert HINT in out
    assert out.index(HINT) < out.index("Aborted: Nothing was deleted.")


def test_dry_run_lists_the_files_so_no_hint(monkeypatch, capsys):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    run_sweeper(monkeypatch, answer=False)
    assert HINT not in capsys.readouterr().out
