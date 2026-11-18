"""After planning a part: its estimate per phase, against DEADLINE, and warnings. It never
waits for input (an unattended hold would idle the host); outside the pilot it refuses, exit 3,
to start without a DEADLINE.

    python3 -I scripts/review.py plan-<part>.tsv

The tiers (the user, 2026-11-18): each plan part is reviewed as it is planned, so no review
sees the whole sweep's estimate. The pilot writes DEADLINE 0 (no budget) when it is absent;
the thesis sweep refuses to start without a DEADLINE written by hand (a unix time, or 0 for
none), since a default computed from one part's estimate would cut every later tier. K-sweep
steps make_plan.py left out (ksweep-dropped-<part>.tsv) are listed as warnings.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sweep import ENGINES, INDEX, K_STEP_MAX_MIN, OPTS, PILOT, PLAN_PARTS, RUN  # noqa: E402

GATE_MIN = 4 / 60  # run_bench.sh's 3 s window + process start
ap = argparse.ArgumentParser()
ap.add_argument("plan", type=Path, help="plan-<part>.tsv, in the run dir")
plan = RUN / ap.parse_args().plan.name
part = plan.stem.removeprefix("plan-")
if part not in PLAN_PARTS:
    ap.error(f"{plan.name} is not a plan part: plan-<part>.tsv with part one of {', '.join(PLAN_PARTS)}")
by_phase: dict[str, float] = {}
n = 0
for line in plan.read_text().splitlines():
    f = line.split("\t")
    by_phase[f[1]] = by_phase.get(f[1], 0.0) + float(f[10]) + GATE_MIN
    n += 1
total = sum(by_phase.values())
print(f"{plan.name} (tier {PLAN_PARTS.get(part, '?')}): {n} steps, est. {total / 60:.1f} h ("
      + ", ".join(f"{p} {m / 60:.1f} h" for p, m in by_phase.items()) + ")")

warnings = []
dl = RUN / "DEADLINE"
if not dl.exists() and PILOT:
    # The pilot's job is to run everything once and measure what it costs, so by default it
    # has no budget (0 = none); a DEADLINE written by hand is kept.
    dl.write_text("0\n")
    print("DEADLINE written: 0 (pilot: none)")
elif not dl.exists():
    print("REVIEW: no DEADLINE. Write the budget by hand (a unix time, or 0 for none), then relaunch.")
    sys.exit(3)
deadline = int(dl.read_text()) or int(time.time() + 10 * 365 * 86400)
left = (deadline - time.time()) / 60
print(f"deadline {time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(deadline))}: {left / 60:.1f} h left")
if total > left:
    warnings.append(f"est. {total / 60:.1f} h exceeds the {left / 60:.1f} h left: the guard will "
                    "skip this part's steps that do not fit, from the part's tail")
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
        # "not run": no probe row, usually a later tier's (the engines on tier-1 workloads
        # before tier 2), but also a probe this tier lost; shown, not warned about.
        nr = sum(1 for i in own.values() for why in i["excluded"].values() if why == "not run")
        excl = sum(len(i["excluded"]) for i in own.values()) - nr
        print(f"{tag} {cell} cost-based: {sum(len(i['criterion']) for i in own.values())} criterion, "
              f"{sum(len(i['side']) for i in own.values())} side, {excl} excluded, {nr} not run")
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
kd = RUN / f"ksweep-dropped-{part}.tsv"
if kd.exists():
    for line in kd.read_text().splitlines():
        b, q, c, k, est, rep = line.split("\t")
        warnings.append(f"K-sweep step left out (est. {est} min > {K_STEP_MAX_MIN}): "
                        f"{b} {q} {c} K={k} r{rep}")
for w in warnings:
    print("REVIEW:", w)
