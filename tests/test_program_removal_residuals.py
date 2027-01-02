from modules.program_removal import _collect_residuals


def test_finds_existing_config_folder(monkeypatch, tmp_path):
    monkeypatch.setattr("modules.program_removal.get_user_home", lambda: tmp_path)

    vlc_config = tmp_path / ".config" / "vlc"
    vlc_config.mkdir(parents=True)

    residuals = _collect_residuals("vlc")

    found_paths = [r["path"] for r in residuals]
    assert vlc_config in found_paths    


def test_alias_finds_folder_with_different_name(monkeypatch, tmp_path):
    monkeypatch.setattr("modules.program_removal.get_user_home", lambda: tmp_path)

    code_folder = tmp_path / ".config" / "Code"
    code_folder.mkdir(parents=True)

    residuals = _collect_residuals("vscode")

    found_paths = [r["path"] for r in residuals]
    assert code_folder in found_paths

def test_empty(monkeypatch,tmp_path):
    monkeypatch.setattr("modules.program_removal.get_user_home", lambda: tmp_path)
    
    residuals = _collect_residuals("Tool")
    assert residuals == []

def test_flatpak(monkeypatch, tmp_path):
    monkeypatch.setattr("modules.program_removal.get_user_home", lambda: tmp_path)
    
    app_folder = tmp_path / ".var" / "app" / "com.spotify.Client"
    app_folder.mkdir(parents=True)

    residuals = _collect_residuals("com.spotify.Client", pm ="flatpak")

    found_paths = [r["path"] for r in residuals]
    assert app_folder in found_paths

def test_only_the_whole_name_matches(monkeypatch,tmp_path):
    # v1.2.1: the partial search is gone. "bar" used to offer foo-bar.
    monkeypatch.setattr("modules.program_removal.get_user_home", lambda: tmp_path)

    own_folder = tmp_path / ".config" / "Bar"
    own_folder.mkdir(parents=True)

    longer_name = tmp_path / ".config" / "foo-bar"
    longer_name.mkdir(parents=True)

    another_folder = tmp_path / ".config" / "barstool"
    another_folder.mkdir(parents=True)

    residuals = _collect_residuals("bar")
    found_paths = [r["path"] for r in residuals]

    assert own_folder in found_paths
    assert longer_name not in found_paths
    assert another_folder not in found_paths

def test_no_duplicate_when_found_twice(monkeypatch, tmp_path):
    monkeypatch.setattr("modules.program_removal.get_user_home", lambda: tmp_path)

    vlc_folder = tmp_path / ".config" / "vlc"
    vlc_folder.mkdir(parents=True)

    residuals = _collect_residuals("vlc")
    found_paths = [r["path"] for r in residuals]

    assert found_paths.count(vlc_folder) == 1
