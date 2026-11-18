"""Host-state sampler for the full sweep. Every 30 s appends

    unix_ts  busy_total  busy_sweep  busy_others  load1  mean_mhz  top3

to logs/host-samples.tsv, so analysis can flag steps that ran under contention (the quiet
gate only checks at step start). busy_sweep is the CPU time of this run's own kermit
processes, so a parallel:8 step does not read as contention (the TreeTrie scaling run's
lesson). Stops when the chain log prints CHAIN_EXIT or FAILED after the sampler started.

    python3 -I scripts/host_sampler.py <run dir>
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

RUN = Path(sys.argv[1])
BIN = str(RUN / "bin") + "/kermit"
OUT = RUN / "logs/host-samples.tsv"
STOP = RUN / "logs/chain.log"
TICK = os.sysconf("SC_CLK_TCK")
NPROC = os.cpu_count()


def stat_total():
    f = open("/proc/stat").readline().split()[1:9]
    v = list(map(int, f))
    return sum(v), v[3] + v[4]  # total, idle + iowait


def sweep_ticks():
    total = 0
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            argv0 = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0", 1)[0].decode()
            if not argv0.startswith(BIN):
                continue
            # Fields after the comm's closing paren: utime and stime are 14 and 15 overall.
            rest = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()
            total += int(rest[11]) + int(rest[12])
        except (OSError, IndexError, ValueError):
            pass
    return total


def stop_lines():
    try:
        return sum(l.startswith(("CHAIN_EXIT", "FAILED")) for l in STOP.read_text().splitlines())
    except OSError:
        return 0


START_STOPS = stop_lines()


def stopped():
    return stop_lines() > START_STOPS


if not OUT.exists():
    OUT.write_text("ts\tbusy_total\tbusy_sweep\tbusy_others\tload1\tmean_mhz\ttop3\n")
while not stopped():
    t0, i0 = stat_total()
    s0, w0 = sweep_ticks(), time.monotonic()
    time.sleep(30)
    t1, i1 = stat_total()
    s1, w1 = sweep_ticks(), time.monotonic()
    busy = NPROC * (1 - (i1 - i0) / max(1, t1 - t0))
    mine = max(0, s1 - s0) / TICK / (w1 - w0)
    mhz = [float(l.split(":")[1]) for l in open("/proc/cpuinfo") if l.startswith("cpu MHz")]
    top = subprocess.run(["ps", "-eo", "pcpu,comm", "--sort=-pcpu", "--no-headers"],
                         capture_output=True, text=True).stdout.split("\n")[:3]
    with OUT.open("a") as f:
        f.write(f"{int(time.time())}\t{busy:.2f}\t{mine:.2f}\t{max(0.0, busy - mine):.2f}\t"
                f"{open('/proc/loadavg').read().split()[0]}\t{sum(mhz) / len(mhz):.0f}\t"
                f"{' '.join(' '.join(t.split()) for t in top)}\n")
