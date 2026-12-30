import pytest

from modules.program_removal import _collect_residuals


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setattr("modules.program_removal.get_user_home", lambda: tmp_path)
    return tmp_path


def mk(home, *rel):
    for r in rel:
        (home / r).mkdir(parents=True)
    return [home / r for r in rel]


def found(pkg):
    return {r["path"] for r in _collect_residuals(pkg)}


def test_stable_suffix_maps_to_the_base_folder(home):
    config, cache = mk(home, ".config/google-chrome", ".cache/google-chrome")
    paths = found("google-chrome-stable")
    assert config in paths
    assert cache in paths


def test_stable_does_not_take_the_beta_channel(home):
    stable, beta = mk(home, ".config/google-chrome", ".config/google-chrome-beta")
    paths = found("google-chrome-stable")
    assert stable in paths
    assert beta not in paths


def test_beta_does_not_take_the_stable_channel(home):
    stable, beta = mk(home, ".config/google-chrome", ".config/google-chrome-beta")
    paths = found("google-chrome-beta")
    assert beta in paths
    assert stable not in paths


def test_vendor_stable_names_without_an_alias(home):
    vivaldi, edge, opera = mk(home, ".config/vivaldi", ".config/microsoft-edge", ".config/opera")
    assert vivaldi in found("vivaldi-stable")
    assert edge in found("microsoft-edge-stable")
    assert opera in found("opera-stable")


def test_brave_channels_are_kept_apart(home):
    stable, beta, nightly = mk(home, ".config/BraveSoftware/Brave-Browser",
                               ".config/BraveSoftware/Brave-Browser-Beta",
                               ".config/BraveSoftware/Brave-Browser-Nightly")
    assert found("brave-browser-beta") & {stable, beta, nightly} == {beta}
    assert found("brave-browser-nightly") & {stable, beta, nightly} == {nightly}


def test_vscode_deb_name_code(home):
    config, ext = mk(home, ".config/Code", ".vscode")
    insiders_cfg, insiders_ext = mk(home, ".config/Code - Insiders", ".vscode-insiders")
    paths = found("code")
    assert {config, ext} <= paths
    assert insiders_cfg not in paths
    assert insiders_ext not in paths


def test_vscode_insiders(home):
    config, ext = mk(home, ".config/Code - Insiders", ".vscode-insiders")
    stable_cfg, = mk(home, ".config/Code")
    paths = found("code-insiders")
    assert {config, ext} <= paths
    assert stable_cfg not in paths


def test_name_search_skips_forks_written_with_spaces(home):
    oss, = mk(home, ".config/Code - OSS")
    assert oss not in found("code")


@pytest.mark.parametrize("pkg", ["steam-launcher", "steam-installer", "steam"])
def test_steam_package_names(home, pkg):
    # Layout from a real machine with steam-launcher installed.
    dot_steam, data = mk(home, ".steam", ".local/share/Steam")
    paths = found(pkg)
    assert {dot_steam, data} <= paths


def test_ubuntu_chromium_browser_name(home):
    config, = mk(home, ".config/chromium")
    assert config in found("chromium-browser")


def test_skype_deb_name(home):
    config, = mk(home, ".config/skypeforlinux")
    assert config in found("skypeforlinux")
