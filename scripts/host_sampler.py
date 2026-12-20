"""Host-state sampler for the full sweep. Every 30 s appends

    unix_ts  busy_total  busy_sweep  busy_others  load1  mean_mhz  top3  [node<N>_used_mib  node<N>_file_mib ...]

to logs/host-samples.tsv, so analysis can flag steps that ran under contention (the quiet
gate only checks at step start). busy_sweep is the CPU time of this run's own kermit
processes, so a parallel:8 step does not read as contention (the TreeTrie scaling run's
lesson).

Per NUMA node (KERMI-5), at the window's end: `used` (MemTotal - MemFree, the kernel's
MemUsed) and `file` (FilePages, the page cache) in MiB, from
/sys/devices/system/node/node<N>/meminfo, one read per node per window and no root needed.
`used - file` is mostly anonymous memory, so a step under `preferred` placement that spills
to node 1 shows as node 1's `used - file` rising above its level before the step (README,
"The over-limit re-run"). The columns come last, so lib.sh's readers (fields 1 and 4) are
unchanged; a host without /sys/devices/system/node records none, and a file whose header an
older sampler wrote keeps its layout (no node columns) when the chain relaunches.

The sweep's processes are read every second (SCAN_S), each pid's CPU time counted from its
previous reading, so a step that exits inside a window loses only its last second. Read at
the window's ends alone, an exited step read as zero and its whole last window went to
busy_others: on the benchmark node (2026-12-08) an 8-thread step's last window read as
2.5-3.4 other cores, over lib.sh's CONTENDED_MAX, and every such step ran three times.

Stops when the chain log prints CHAIN_EXIT or FAILED after the sampler started.

    python3 -I scripts/host_sampler.py <run dir>
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

WINDOW_S = 30  # one sample per window; lib.sh's contention_during takes a sample to cover [ts - 30, ts]
SCAN_S = 1     # the sweep's processes are re-read this often inside a window
TICK = os.sysconf("SC_CLK_TCK")
NPROC = os.cpu_count()
NODE_DIR = Path("/sys/devices/system/node")
HEADER = ["ts", "busy_total", "busy_sweep", "busy_others", "load1", "mean_mhz", "top3"]


def stat_total():
    f = open("/proc/stat").readline().split()[1:9]
    v = list(map(int, f))
    return sum(v), v[3] + v[4]  # total, idle + iowait


def sweep_ticks(prefix: str) -> dict[int, int]:
    """{pid: utime + stime, in clock ticks} of the processes whose argv[0] starts with `prefix`."""
    ticks = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            argv0 = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0", 1)[0].decode()
            if not argv0.startswith(prefix):
                continue
            # Fields after the comm's closing paren: utime and stime are 14 and 15 overall.
            rest = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
            ticks[int(pid)] = int(rest[11]) + int(rest[12])
        except (OSError, IndexError, ValueError):
            pass
    return ticks


def ticks_between(before: dict[int, int], after: dict[int, int]) -> int:
    """The ticks the processes in `after` used since `before`. A pid first seen in `after`
    started in between and counts from zero; a pid gone from `after` exited, and what it used
    since `before` is lost (at most one scan's worth)."""
    return sum(max(0, t - before.get(pid, 0)) for pid, t in after.items())


def window_ticks(scan, pause, scans: int) -> int:
    """The ticks the sweep's processes used over one window: `scan()` once, then `scans`
    times `pause(k)` (k = 1..scans) and `scan()` again, summing each pid's gain."""
    seen, used = scan(), 0
    for k in range(1, scans + 1):
        pause(k)
        now = scan()
        used += ticks_between(seen, now)
        seen = now
    return used


def numa_nodes(root: Path = NODE_DIR) -> list[int]:
    """The NUMA node numbers under `root` (its `node<N>` entries), sorted; [] when `root` is
    missing (a kernel without NUMA)."""
    try:
        return sorted(int(p.name[4:]) for p in root.iterdir() if re.fullmatch(r"node\d+", p.name))
    except OSError:
        return []


def node_memory_mib(node: int, root: Path = NODE_DIR) -> tuple[int, int] | None:
    """(used, file) of NUMA node `node`, in MiB, from its meminfo, whose lines read
    `Node 0 MemTotal:  394910604 kB`: used is MemUsed (MemTotal - MemFree where the kernel
    gives no MemUsed), file is FilePages. None when the file is unreadable or lacks them."""
    kib = {}
    try:
        for line in (root / f"node{node}" / "meminfo").read_text().splitlines():
            f = line.split()
            if len(f) >= 4 and f[0] == "Node":
                kib[f[2].rstrip(":")] = int(f[3])
    except (OSError, ValueError):
        return None
    if "MemTotal" not in kib or "MemFree" not in kib:
        return None
    used = kib.get("MemUsed", kib["MemTotal"] - kib["MemFree"])
    return used // 1024, kib.get("FilePages", 0) // 1024


def node_header(nodes: list[int]) -> list[str]:
    return [f"node{n}_{k}_mib" for n in nodes for k in ("used", "file")]


def recorded_nodes(out: Path, nodes: list[int]) -> list[int]:
    """The nodes whose columns `out` records: all of `nodes` for a new file (its header is
    written with them), and for an existing file those its header names, so a relaunch onto a
    file an older sampler began keeps that file's layout."""
    try:
        with out.open() as f:
            header = f.readline().rstrip("\n").split("\t")
    except OSError:
        return nodes
    return [n for n in nodes if f"node{n}_used_mib" in header]


def node_fields(nodes: list[int], root: Path = NODE_DIR) -> list[str]:
    """One sample's node columns, `-` for a node whose meminfo could not be read."""
    out = []
    for n in nodes:
        m = node_memory_mib(n, root)
        out += ["-", "-"] if m is None else [str(m[0]), str(m[1])]
    return out


def stop_lines(log: Path) -> int:
    try:
        return sum(l.startswith(("CHAIN_EXIT", "FAILED")) for l in log.read_text().splitlines())
    except OSError:
        return 0


def main(run: Path) -> None:
    prefix = str(run / "bin") + "/kermit"
    out, log = run / "logs/host-samples.tsv", run / "logs/chain.log"
    start_stops = stop_lines(log)
    nodes = recorded_nodes(out, numa_nodes())
    if not out.exists():
        out.write_text("\t".join(HEADER + node_header(nodes)) + "\n")
    while stop_lines(log) <= start_stops:
        t0, i0 = stat_total()
        w0 = time.monotonic()
        used = window_ticks(lambda: sweep_ticks(prefix),
                            lambda k: time.sleep(max(0.0, w0 + k * SCAN_S - time.monotonic())),
                            WINDOW_S // SCAN_S)
        t1, i1 = stat_total()
        w1 = time.monotonic()
        busy = NPROC * (1 - (i1 - i0) / max(1, t1 - t0))
        mine = used / TICK / (w1 - w0)
        mhz = [float(l.split(":")[1]) for l in open("/proc/cpuinfo") if l.startswith("cpu MHz")]
        top = subprocess.run(["ps", "-eo", "pcpu,comm", "--sort=-pcpu", "--no-headers"],
                             capture_output=True, text=True).stdout.split("\n")[:3]
        mem = node_fields(nodes)
        with out.open("a") as f:
            f.write(f"{int(time.time())}\t{busy:.2f}\t{mine:.2f}\t{max(0.0, busy - mine):.2f}\t"
                    f"{open('/proc/loadavg').read().split()[0]}\t{sum(mhz) / len(mhz):.0f}\t"
                    f"{' '.join(' '.join(t.split()) for t in top)}"
                    + "".join("\t" + v for v in mem) + "\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
