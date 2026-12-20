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


MEMINFO = """Node {n} MemTotal:       402653184 kB
Node {n} MemFree:        {free} kB
Node {n} MemUsed:        {used} kB
Node {n} Active:          4225728 kB
Node {n} FilePages:      {file} kB
Node {n} AnonPages:       1048576 kB
"""


def fake_nodes(root: Path, nodes: dict[int, tuple[int, int, int]]) -> Path:
    """A /sys/devices/system/node stand-in: `node<N>/meminfo` per node (free, used, file in
    KiB), beside the entries that are not nodes."""
    root.mkdir()
    for name in ("possible", "online", "has_memory", "power"):
        (root / name).write_text("0-1\n")
    for n, (free, used, file) in nodes.items():
        (root / f"node{n}").mkdir()
        (root / f"node{n}/meminfo").write_text(MEMINFO.format(n=n, free=free, used=used, file=file))
    return root


def test_node_memory_is_read_per_node_in_mib(tmp_path):
    """KERMI-5: per-node used memory and page cache in MiB, from each node's meminfo; a node
    without MemUsed falls back to MemTotal - MemFree; a host without the directory has none."""
    from host_sampler import node_fields, node_header, node_memory_mib, numa_nodes
    gib = 1024 * 1024  # KiB
    root = fake_nodes(tmp_path / "node", {0: (16 * gib, 368 * gib, 2 * gib), 1: (380 * gib, 4 * gib, 3 * gib)})
    assert numa_nodes(root) == [0, 1]
    assert node_memory_mib(0, root) == (368 * 1024, 2 * 1024)
    assert node_header([0, 1]) == ["node0_used_mib", "node0_file_mib", "node1_used_mib", "node1_file_mib"]
    assert node_fields([0, 1], root) == ["376832", "2048", "4096", "3072"]
    # No MemUsed line (an older kernel): MemTotal - MemFree.
    (root / "node1/meminfo").write_text("Node 1 MemTotal: 402653184 kB\nNode 1 MemFree: 398458880 kB\n")
    assert node_memory_mib(1, root) == (4096, 0)
    (root / "node1/meminfo").unlink()
    assert node_fields([0, 1], root)[2:] == ["-", "-"]  # unreadable: a placeholder, not a crash
    assert numa_nodes(tmp_path / "missing") == []


def test_node_columns_come_last_and_keep_an_older_files_layout(tmp_path):
    """The node columns follow `top3`, so lib.sh's readers (fields 1 and 4) are unchanged; a
    relaunch onto a file an older sampler began records no node columns, keeping its rows
    aligned with its header."""
    from host_sampler import HEADER, node_header, recorded_nodes
    assert (HEADER + node_header([0, 1]))[:7] == HEADER and HEADER[0] == "ts" and HEADER[3] == "busy_others"
    out = tmp_path / "host-samples.tsv"
    assert recorded_nodes(out, [0, 1]) == [0, 1]  # a new file
    out.write_text("\t".join(HEADER) + "\n1\t1.00\t0.50\t0.50\t0.4\t2000\tx\n")
    assert recorded_nodes(out, [0, 1]) == []
    out.write_text("\t".join(HEADER + node_header([0, 1])) + "\n")
    assert recorded_nodes(out, [0, 1]) == [0, 1]
