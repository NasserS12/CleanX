import pytest

from core import state
from modules import user_cache as uc


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr(uc, "get_user_home", lambda: tmp_path)
    monkeypatch.setattr("core.fs_utils.check_sudo_status", lambda: False)
    monkeypatch.setattr(uc, "wait_for_enter", lambda: None)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    (tmp_path / ".npm").mkdir()
    (tmp_path / ".npm" / "cache.bin").write_text("cache")
    (tmp_path / ".bash_history").write_text("ls\ncd\n")
    (tmp_path / ".local/share/Trash/files").mkdir(parents=True)
    (tmp_path / ".local/share/Trash/files/photo.jpg").write_text("jpg")
    return tmp_path


def answer(monkeypatch, cache=True, history=False, trash=False):
    """Answer each prompt by what it asks about; record every prompt."""
    asked = []

    def fake(prompt, default_no=True):
        asked.append((prompt, default_no))
        if "history" in prompt.lower():
            return history
        if "trash" in prompt.lower():
            return trash
        return cache

    monkeypatch.setattr(uc, "ask_yes_no", fake)
    return asked


def test_cache_wipe_keeps_history_and_trash_by_default(home, monkeypatch):
    answer(monkeypatch, cache=True)
    uc.manage_user_cache()
    assert not (home / ".npm" / "cache.bin").exists()
    assert (home / ".bash_history").exists()
    assert (home / ".local/share/Trash/files/photo.jpg").exists()


def test_history_is_deleted_only_when_chosen(home, monkeypatch):
    answer(monkeypatch, cache=True, history=True, trash=False)
    uc.manage_user_cache()
    assert not (home / ".bash_history").exists()
    assert (home / ".local/share/Trash/files/photo.jpg").exists()


def test_trash_is_emptied_only_when_chosen(home, monkeypatch):
    answer(monkeypatch, cache=False, history=False, trash=True)
    uc.manage_user_cache()
    assert (home / ".npm" / "cache.bin").exists()
    assert (home / ".bash_history").exists()
    assert not (home / ".local/share/Trash/files/photo.jpg").exists()


def test_opt_in_prompts_default_to_no(home, monkeypatch):
    asked = answer(monkeypatch)
    uc.manage_user_cache()
    opt_in = [d for p, d in asked if "history" in p.lower() or "trash" in p.lower()]
    assert len(opt_in) == 2
    assert all(default_no for default_no in opt_in)


def test_opt_in_items_are_offered_even_without_cache(home, monkeypatch):
    (home / ".npm" / "cache.bin").unlink()
    (home / ".npm").rmdir()
    asked = answer(monkeypatch, history=True)
    uc.manage_user_cache()
    assert any("history" in p.lower() for p, _ in asked)
    assert not (home / ".bash_history").exists()


def test_dry_run_deletes_nothing_even_if_all_chosen(home, monkeypatch):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    answer(monkeypatch, cache=True, history=True, trash=True)
    uc.manage_user_cache()
    assert (home / ".npm" / "cache.bin").exists()
    assert (home / ".bash_history").exists()
    assert (home / ".local/share/Trash/files/photo.jpg").exists()
