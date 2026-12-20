"""Runs one command and prints its wall time and peak RSS (the children's ru_maxrss), for
the pilot's generation steps (gen_scale.sh): what each scale-up candidate costs to make.

    python3 -I scripts/measure.py <label> <command> [args...]

Prints `MEASURE <label> rc=<rc> wall_s=<s> max_rss_mb=<mib>` last and exits with the
command's status. The peak is the largest single process's, not the tree's sum. Like a probe
row's (probe.py), `max_rss_mb` is `ru_maxrss` / 1024, so MiB (Linux gives KiB; KERMI-6), and
check_scale.py reads it as such.
"""

from __future__ import annotations

import resource
import subprocess
import sys
import time


def main() -> int:
    label, cmd = sys.argv[1], sys.argv[2:]
    t0 = time.monotonic()
    rc = subprocess.call(cmd)
    wall = time.monotonic() - t0
    rss_mb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    print(f"MEASURE {label} rc={rc} wall_s={wall:.1f} max_rss_mb={rss_mb:.0f}", flush=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
