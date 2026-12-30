import subprocess

import pytest

from core import state
from modules import memory_optimization as mo

GIB = 1024 * 1024  # in kB, the unit used by /proc/meminfo and /proc/swaps

SWAPS_HEADER = "Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n"


def write_proc(tmp_path, monkeypatch, mem_total, mem_available, swap_lines):
    meminfo = tmp_path / "meminfo"
    meminfo.write_text(
        f"MemTotal:       {mem_total} kB\n"
        f"MemFree:        1000 kB\n"
        f"MemAvailable:   {mem_available} kB\n"
    )
    swaps = tmp_path / "swaps"
    swaps.write_text(SWAPS_HEADER + "".join(line + "\n" for line in swap_lines))
    monkeypatch.setattr(mo, "_MEMINFO_PATH", meminfo)
    monkeypatch.setattr(mo, "_SWAPS_PATH", swaps)


@pytest.fixture
def commands(monkeypatch):
    """Record every subprocess.run call instead of running it, and answer
    'yes' to the confirmation prompt."""
    calls = []

    def fake_run(cmd, *args, **kwargs):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(mo, "ask_yes_no", lambda *a, **k: True)
    monkeypatch.setattr(mo, "wait_for_enter", lambda: None)
    monkeypatch.setattr(state, "HAS_SUDO_PERM", True)
    monkeypatch.setattr(state, "IS_DRY_RUN", False)
    return calls


def swap_commands(calls):
    return [c for c in calls if "swapoff" in c or "swapon" in c]


def test_read_swaps_parses_devices_and_escaped_names(tmp_path, monkeypatch):
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [
        "/dev/zram0                              partition\t4194300\t\t1024\t\t100",
        "/swap\\040file.img                       file\t\t2097148\t\t0\t\t-2",
    ])
    swaps = mo._read_swaps()
    assert swaps == [
        {"device": "/dev/zram0", "size_kb": 4194300, "used_kb": 1024, "priority": 100},
        {"device": "/swap file.img", "size_kb": 2097148, "used_kb": 0, "priority": -2},
    ]


def test_refuses_swap_cycle_when_swap_does_not_fit_in_ram(tmp_path, monkeypatch, commands):
    # 2 GiB of swap in use, only 1 GiB of RAM available: swapoff would
    # force the OOM killer to terminate processes.
    write_proc(tmp_path, monkeypatch, 8 * GIB, 1 * GIB, [
        "/swap.img                               file\t\t4194300\t\t2097152\t\t-2",
    ])
    mo.manage_memory_optimization()
    assert swap_commands(commands) == []


def test_refuses_when_only_the_safety_margin_is_missing(tmp_path, monkeypatch, commands):
    # Available RAM covers used swap exactly, but leaves no margin.
    write_proc(tmp_path, monkeypatch, 8 * GIB, 2 * GIB, [
        "/swap.img                               file\t\t4194300\t\t2097152\t\t-2",
    ])
    mo.manage_memory_optimization()
    assert swap_commands(commands) == []


def test_cycles_exactly_the_active_devices(tmp_path, monkeypatch, commands):
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [
        "/dev/zram0                              partition\t4194300\t\t1048576\t\t100",
        "/swap.img                               file\t\t4194300\t\t0\t\t-2",
    ])
    mo.manage_memory_optimization()
    assert swap_commands(commands) == [
        ["sudo", "swapoff", "/dev/zram0"],
        ["sudo", "swapoff", "/swap.img"],
        ["sudo", "swapon", "-p", "100", "/dev/zram0"],
        ["sudo", "swapon", "/swap.img"],
    ]


def test_only_reenables_devices_that_were_turned_off(tmp_path, monkeypatch, commands):
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [
        "/dev/zram0                              partition\t4194300\t\t1048576\t\t100",
        "/swap.img                               file\t\t4194300\t\t0\t\t-2",
    ])

    def fake_run(cmd, *args, **kwargs):
        commands.append(list(cmd))
        failed = cmd[-2:] == ["swapoff", "/swap.img"]
        return subprocess.CompletedProcess(cmd, 1 if failed else 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    mo.manage_memory_optimization()
    assert ["sudo", "swapon", "/swap.img"] not in commands
    assert ["sudo", "swapon", "-p", "100", "/dev/zram0"] in commands


def test_no_swap_active_skips_swap_cycle(tmp_path, monkeypatch, commands):
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [])
    mo.manage_memory_optimization()
    assert swap_commands(commands) == []


def test_never_uses_swapoff_all(tmp_path, monkeypatch, commands):
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [
        "/swap.img                               file\t\t4194300\t\t1048576\t\t-2",
    ])
    mo.manage_memory_optimization()
    assert not any("-a" in c for c in swap_commands(commands))


def test_dry_run_executes_nothing(tmp_path, monkeypatch, commands):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [
        "/swap.img                               file\t\t4194300\t\t1048576\t\t-2",
    ])
    mo.manage_memory_optimization()
    # Only the read-only memory snapshot may run in Dry Run.
    assert all(c == ["free", "-h"] for c in commands)


def test_zero_used_swap_skips_cycle_and_says_so(tmp_path, monkeypatch, commands, capsys):
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [
        "/swap.img                               file\t\t4194300\t\t0\t\t-2",
    ])
    mo.manage_memory_optimization()
    assert swap_commands(commands) == []
    assert "nothing to move back into RAM" in capsys.readouterr().out


def test_dry_run_reports_no_change_and_skips_new_snapshot(tmp_path, monkeypatch, commands, capsys):
    monkeypatch.setattr(state, "IS_DRY_RUN", True)
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [
        "/swap.img                               file\t\t4194300\t\t1048576\t\t-2",
    ])
    mo.manage_memory_optimization()
    out = capsys.readouterr().out
    assert "Dry run complete. Nothing was changed." in out
    assert "Done." not in out
    assert "New Memory Snapshot" not in out
    assert commands.count(["free", "-h"]) == 1


def test_real_mode_still_shows_done_and_new_snapshot(tmp_path, monkeypatch, commands, capsys):
    write_proc(tmp_path, monkeypatch, 16 * GIB, 8 * GIB, [
        "/swap.img                               file\t\t4194300\t\t1048576\t\t-2",
    ])
    mo.manage_memory_optimization()
    out = capsys.readouterr().out
    assert "Done." in out
    assert "New Memory Snapshot" in out
    assert commands.count(["free", "-h"]) == 2


def test_swapoff_has_no_time_limit_but_swapon_keeps_it(tmp_path, monkeypatch, commands, capsys):
    # On a USB drive swapoff moved 22 MB/s, so 1.3 GB of used swap already
    # takes more than the 60-second default. The precheck has made sure
    # the data fits in RAM, so wait for it.
    timeouts = {}
    real_run = mo._run

    def spy(cmd, use_sudo=False, **kwargs):
        timeouts[cmd[0]] = kwargs.get("timeout", "default")
        return real_run(cmd, use_sudo, **kwargs)

    monkeypatch.setattr(mo, "_run", spy)
    write_proc(tmp_path, monkeypatch, 8 * GIB, 6 * GIB, [
        "/swap.img                               file\t\t4194300\t\t2097152\t\t-2",
    ])
    mo.manage_memory_optimization()
    assert timeouts["swapoff"] is None
    assert timeouts["swapon"] == "default"
    assert "several minutes" in capsys.readouterr().out


def run_and_capture(monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(mo, "ask_yes_no", lambda p, default_no=True: asked.append(p) or True)
    mo.manage_memory_optimization()
    return asked, capsys.readouterr().out


@pytest.mark.parametrize("swap_lines, mem_available", [
    (["/swap.img  file\t\t4194300\t\t4194300\t\t-2"], 2 * GIB),   # REFUSED: does not fit
    (["/swap.img  file\t\t4194300\t\t0\t\t-2"], 6 * GIB),         # skipped: swap is empty
    ([], 6 * GIB),                                                  # skipped: no swap
])
def test_question_and_result_say_swap_is_not_touched(tmp_path, monkeypatch, commands, capsys,
                                                     swap_lines, mem_available):
    write_proc(tmp_path, monkeypatch, 8 * GIB, mem_available, swap_lines)
    asked, out = run_and_capture(monkeypatch, capsys)
    assert any("Clear the page cache only? Swap will not be touched." in p for p in asked)
    assert "Done. Swap was not changed." in out
    assert swap_commands(commands) == []


def test_cycle_keeps_its_question_and_plain_done(tmp_path, monkeypatch, commands, capsys):
    write_proc(tmp_path, monkeypatch, 8 * GIB, 6 * GIB, ["/swap.img  file\t\t4194300\t\t1048576\t\t-2"])
    asked, out = run_and_capture(monkeypatch, capsys)
    assert not any("Swap will not be touched" in p for p in asked)
    assert "Swap was not changed" not in out
    assert "Done." in out
