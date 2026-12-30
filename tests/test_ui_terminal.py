import pytest

from ui import terminal


@pytest.mark.parametrize("options, text", [
    (["0", "1", "2"], "Please choose 0, 1 or 2."),
    (["0", "1"], "Please choose 0 or 1."),
    ([str(i) for i in range(8)], "Please choose a number from 0 to 7."),
    (["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "H", "h", "10"], "Please choose a number from 0 to 10, or H."),
    (["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "H", "h"], "Please choose a number from 0 to 9, or H."),
])
def test_choice_hint_says_what_to_type(options, text):
    assert terminal._choice_hint(options) == text


def test_invalid_choice_shows_the_hint_and_asks_again(monkeypatch, capsys):
    answers = iter(["", "5", "2"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(terminal, "_flush_stdin", lambda: None)
    monkeypatch.setattr(terminal.time, "sleep", lambda s: None)
    assert terminal.ask_choice(["0", "1", "2"]) == "2"
    out = capsys.readouterr().out
    assert "Operational mismatch" not in out
    assert out.count("Please choose 0, 1 or 2.") == 2
