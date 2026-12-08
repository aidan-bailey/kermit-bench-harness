"""host_sampler.py's attribution of the sweep's own CPU time (the benchmark node, 2026-12-08:
a step that exited inside a window read as other users' load)."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import host_sampler  # noqa: E402
from host_sampler import ticks_between, window_ticks  # noqa: E402

HZ = 100        # clock ticks per second in these snapshots
THREADS = 8     # a presized:8 step
CONTENDED_MAX = 2.5  # lib.sh


def step_exiting_at(exit_s: float, window_s: int = 30):
    """Snapshots, one per second, of a window in which an 8-thread step runs from before the
    window until `exit_s`; a second process (pid 7) starts at 10 s and runs one core."""
    snaps = []
    for s in range(window_s + 1):
        snap = {}
        if s <= exit_s:
            snap[42] = 1_000_000 + THREADS * HZ * s
        if s >= 10:
            snap[7] = HZ * (s - 10)
        snaps.append(snap)
    return snaps


def test_ticks_between_counts_new_pids_from_zero_and_drops_exited_ones():
    assert ticks_between({1: 100, 2: 50}, {1: 130, 3: 20}) == 30 + 20
    assert ticks_between({1: 100}, {1: 90}) == 0  # a reused pid never subtracts


def test_a_step_exiting_mid_window_stays_the_sweeps():
    snaps = step_exiting_at(20.5)
    used = window_ticks(lambda: snaps.pop(0), lambda k: None, 30)
    # Busy over the window: 8 cores for 20.5 s plus 1 core for 20 s.
    busy = (THREADS * 20.5 + 20) / 30
    others = busy - used / HZ / 30
    assert 0 <= others < 0.3  # only the step's last half second is lost
    # Read at the window's ends alone (the sampler before 2026-12-08), the step read as zero.
    snaps = step_exiting_at(20.5)
    first_last = iter([snaps[0], snaps[-1]])
    ends = window_ticks(lambda: next(first_last), lambda k: None, 1)
    assert busy - ends / HZ / 30 > CONTENDED_MAX


def test_sweep_ticks_finds_a_live_process_by_argv0():
    argv0 = open("/proc/self/cmdline", "rb").read().split(b"\0", 1)[0].decode()
    ticks = host_sampler.sweep_ticks(argv0)
    assert os.getpid() in ticks and ticks[os.getpid()] >= 0
    assert host_sampler.sweep_ticks("/no/such/binary") == {}
