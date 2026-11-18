"""After planning: the plan's estimate per phase, against DEADLINE, and warnings. It never
holds the chain (an unattended hold would idle the host).

The budget default is the 2026-10-24 sweep's, set from the plan estimate. When DEADLINE is
absent, this writes now + SLACK x the estimate; gate waits and contention re-runs are not
in the estimate. A DEADLINE written by hand beforehand (the user's budget) is kept.

    python3 -I scripts/review.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sweep import ENGINES, INDEX, OPTS, PILOT, RUN  # noqa: E402

SLACK = 1.3
GATE_MIN = 4 / 60  # run_bench.sh's 3 s window + process start
by_phase: dict[str, float] = {}
n = 0
for line in (RUN / "plan.tsv").read_text().splitlines():
    f = line.split("\t")
    by_phase[f[1]] = by_phase.get(f[1], 0.0) + float(f[10]) + GATE_MIN
    n += 1
total = sum(by_phase.values())
print(f"plan: {n} steps, est. {total / 60:.1f} h ("
      + ", ".join(f"{p} {m / 60:.1f} h" for p, m in by_phase.items()) + ")")

warnings = []
dl = RUN / "DEADLINE"
if not dl.exists() and PILOT:
    # The pilot's job is to run everything once and measure what it costs, so by default it
    # has no budget (0 = none); a DEADLINE written by hand is kept.
    dl.write_text("0\n")
    print("DEADLINE written: 0 (pilot: none)")
elif not dl.exists():
    dl.write_text(f"{int(time.time() + SLACK * total * 60)}\n")
    print(f"DEADLINE written: {SLACK} x the estimate")
deadline = int(dl.read_text()) or int(time.time() + 10 * 365 * 86400)
left = (deadline - time.time()) / 60
print(f"deadline {time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(deadline))}: {left / 60:.1f} h left")
if total > left:
    warnings.append(f"est. {total / 60:.1f} h exceeds the {left / 60:.1f} h left: the guard will "
                    "skip what does not fit (the last replicate first)")
sets = json.loads((RUN / "queries.json").read_text())
for tag, t in sets.items():
    for o in OPTS:
        crit = sum(len(b["by_opt"][o]["criterion"]) for b in t["benches"].values())
        side = sum(len(b["by_opt"][o]["side"]) for b in t["benches"].values())
        excl = sum(len(b["by_opt"][o]["excluded"]) for b in t["benches"].values())
        print(f"{tag} {o}: {crit} criterion, {side} side, {excl} excluded")
        if excl:
            warnings.append(f"{tag} {o}: {excl} queries excluded")
    for cell in (INDEX, *ENGINES):
        own = {b: (v["index"] if cell == INDEX else v["engines"][cell]) for b, v in t["benches"].items()}
        excl = sum(len(i["excluded"]) for i in own.values())
        print(f"{tag} {cell} cost-based: {sum(len(i['criterion']) for i in own.values())} criterion, "
              f"{sum(len(i['side']) for i in own.values())} side, {excl} excluded")
        if excl:
            warnings.append(f"{tag} {cell}: {excl} queries excluded (the shared cells ran them)")
        dropped_own = {b: i["dropped"] for b, i in own.items() if i["dropped"]}
        if dropped_own:
            warnings.append(f"{tag}: {cell} cell dropped (memory) {dropped_own}")
    cells = {b: v["dropped_cells"] for b, v in t["benches"].items() if v["dropped_cells"]}
    if cells:
        warnings.append(f"{tag}: cells dropped (memory) {cells}")
    dropped = [k for k, v in t["arms"].items() if not v["keep"]]
    if dropped:
        warnings.append(f"{tag}: arms dropped {dropped}")
for w in warnings:
    print("REVIEW:", w)
