"""Host-state sampler for the full sweep. Every 30 s appends

    unix_ts  busy_total  busy_sweep  busy_others  load1  mean_mhz  top3

to logs/host-samples.tsv, so analysis can flag steps that ran under contention (the quiet
gate only checks at step start). busy_sweep is the CPU time of this run's own kermit
processes, so a parallel:8 step does not read as contention (the TreeTrie scaling run's
lesson).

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
import subprocess
import sys
import time
from pathlib import Path

WINDOW_S = 30  # one sample per window; lib.sh's contention_during takes a sample to cover [ts - 30, ts]
SCAN_S = 1     # the sweep's processes are re-read this often inside a window
TICK = os.sysconf("SC_CLK_TCK")
NPROC = os.cpu_count()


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


def stop_lines(log: Path) -> int:
    try:
        return sum(l.startswith(("CHAIN_EXIT", "FAILED")) for l in log.read_text().splitlines())
    except OSError:
        return 0


def main(run: Path) -> None:
    prefix = str(run / "bin") + "/kermit"
    out, log = run / "logs/host-samples.tsv", run / "logs/chain.log"
    start_stops = stop_lines(log)
    if not out.exists():
        out.write_text("ts\tbusy_total\tbusy_sweep\tbusy_others\tload1\tmean_mhz\ttop3\n")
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
        with out.open("a") as f:
            f.write(f"{int(time.time())}\t{busy:.2f}\t{mine:.2f}\t{max(0.0, busy - mine):.2f}\t"
                    f"{open('/proc/loadavg').read().split()[0]}\t{sum(mhz) / len(mhz):.0f}\t"
                    f"{' '.join(' '.join(t.split()) for t in top)}\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
