"""Turns the prescreen (prescreen/probe.jsonl, label `pre`) into the sweep's query sets.
The rule is the 2026-10-24 sweep's: the 2026-10-02 and 2026-10-07 sweeps' discipline, with
cost-based and cardinality as the only optimisers, as amended twice on 2026-10-25. Since
2026-11-18 cost-based is the only optimiser (sweep.OPTS; the user dropped cardinality), so
`by_opt` holds one entry and amendment 2's cross-optimiser subset no longer arises. It is
fixed before the prescreen runs:

- One set per benchmark and optimiser, shared by all three cells (default Layouts).
- Criterion set: verified on every cell under that optimiser, with count time and build
  time (`bench probe`'s single runs) <= CRIT_MAX_S on every cell.
- Side set: verified on every cell, but above CRIT_MAX_S on one. It is timed by
  `bench probe` (single runs, verified, probe.py), not Criterion.
- Excluded: timed out (probe watchdog, QUERY_TIMEOUT_S) on one cell under that optimiser, or
  skipped (a row of probe.py's cross-cell skip rule, which it wrote from 2026-10-25 until
  2026-12-10; probe.py now runs every cell to its own watchdog).
- Amendment 1, after the 12 GiB cap killed JOB template 6 on HashTrie: a query killed by
  the chain's memory cap drops that (benchmark, cell), not the query. The benchmark's sets
  are taken over the cells left (`cells`, `dropped_cells`).
- Amendment 2, the user's "b": sets are per optimiser (`by_opt`). A query that times out
  only under cardinality (JOB 8c, 8d, 16b, ...) stays in cost-based's set, and
  cardinality's timeout is a finding. Cross-optimiser comparisons use the shared subset.

The tiers (the user, 2026-11-18): `select_queries.py --tier N` runs after tier N's
prescreen. It recomputes every set from every probe row so far, which is deterministic, so a
lower tier's sets come out as they were; it checks that (`frozen_changes`) and exits 4 without
writing if any set a lower tier has timed would move. It writes queries-t<N>.json and
queries.json (the latest tier's, which stage.py, make_plan.py and review.py read), and at
tier 1 the K sweep's selection, ksweep.json (ksweep.py). Rows of an optimiser outside
sweep.OPTS (WatDiv under cardinality, tier 2) live in prescreen/cardinality.jsonl and are
ignored here.

The index cell (sweep.INDEX, the binary hash join; the user, 2026-11-03) is cost-based only
and has its own sets (`index`), drawn from the shared cost-based sets, which it never
changes:
- from the shared Criterion set: its Criterion set when verified with count and build time
  <= CRIT_MAX_S, its side set when verified above that;
- from the shared side set: its side set when verified, so a query the shared cells time by
  single runs is timed that way on it too;
- excluded when it timed out (a finding: the binary join cannot run what the shared cells
  ran, within QUERY_TIMEOUT_S), was skipped, or was not run;
- a query killed by the memory cap drops the index cell on that benchmark (`dropped`), as
  amendment 1 drops a shared cell.

The external engines (sweep.ENGINES, DuckDB and Nemo; the user, 2026-11-05) take the same
rule as the index cell (`own_sets`), each from its own cost-based probe, with its time the
larger of its build and its count (Nemo counts by materializing). A Nemo query over
`--materialize-max-bytes` runs nothing and verifies nothing; it is excluded as over the
limit, not counted as wrong (probe.py records the note).

Arms (cost-based guards): an arm is dropped for a (benchmark, cell) when any of its
Criterion-set queries timed out or was killed under it, or when its estimated step exceeds
ARM_MAX_MIN (a step runs every query). The estimate is sweep.query_seconds for
`build iteration space`, the same model make_plan.py uses, plus `end-to-end` for the guards
whose arm measures it (sweep.E2E_GUARDS: `lazy`, the paper unit and its ablation), and with
a lazy arm's `iteration` on a fresh build per sample (sweep.LAZY_GUARDS). The `materialize`
guard (the engine phase's `mat` units) is estimated for `materialize` alone, and runs on the
index cell too, over the index cell's Criterion set.

A wrong count or a failure anywhere is a correctness problem: exit 3, and the chain stops.
Writes queries-t<N>.json and queries.json (and ksweep.json at tier 1); nothing when it exits 3 or 4.

    python3 -I select_queries.py --tier N
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ksweep import select as ksweep_select  # noqa: E402
from sweep import (CALIB, CELLS, CRIT_MAX_S, E2E_GUARDS, ENGINES, INDEX, K_QUERIES,  # noqa: E402
                   LAZY_GUARDS, OPTS, PILOT, RUN, TIERS, WORKLOADS, query_seconds)

ARM_MAX_MIN = 40
# The pilot (sweep.PILOT) trims every shared set before anything is drawn from it: at most
# PILOT_CRITERION Criterion queries (the cheapest, the median and the dearest by the same
# cost the rule above uses, so both ends of the cost model are exercised) and PILOT_SIDE side
# queries (the cheapest). The rest are listed under `trimmed`, never `excluded`, so the
# prescreen's exclusions stay readable. The index cell's and the engines' sets are drawn
# from the trimmed sets, and the arm guards are judged over them, as in the sweep.
PILOT_CRITERION = 3
PILOT_SIDE = 1


def pilot_trim(queries, cost):
    """`queries` cut to the pilot's picks, in their original order."""
    if len(queries) <= PILOT_CRITERION:
        return list(queries)
    by_cost = sorted(queries, key=lambda q: (cost[q], q))
    picks = {by_cost[0], by_cost[len(by_cost) // 2], by_cost[-1]}
    return [q for q in queries if q in picks]


def load():
    rec = {}
    for l in (RUN / "prescreen/probe.jsonl").read_text().splitlines():
        r = json.loads(l)
        if r["label"] == "pre" and r["optimiser"] in OPTS:
            rec[(r["bench"].removesuffix("-pre"), r["cell"], r["optimiser"], r["arm"], r["query"])] = r
    return rec


def over_limit(r):
    """A non-streaming engine (Nemo) over `--materialize-max-bytes` runs nothing and so
    verifies nothing: a limit, not a wrong count (probe.py records the note)."""
    return r["status"] == "unverified" and r.get("materialize_note")


def own_sets(rec, bench, shared, bad, cell):
    """The sets of a cell with sets of its own (the index cell, an engine) on `bench`, from
    `shared`, the shared cost-based sets. Its time is the larger of its build and its count
    (an engine that cannot stream counts by materializing)."""
    mine = {q: r for (b, c, o, a, q), r in sorted(rec.items()) if (b, c, a) == (bench, cell, "default")}
    for q, r in mine.items():  # a wrong count anywhere stops the chain, in a set or not
        if r["status"] not in ("verified", "timeout", "skipped", "killed") and not over_limit(r):
            bad.append((bench, q, "cost-based", cell, r["status"], r.get("tail", "")[-300:]))
    killed = [f"{q} killed (rss {r.get('max_rss_mb')} MiB)" for q, r in mine.items() if r["status"] == "killed"]
    if killed:  # amendment 1, as for a shared cell: a kill anywhere drops the benchmark
        return {"criterion": [], "side": [], "excluded": {}, "dropped": killed[0]}
    crit, side, excl = [], [], {}
    for q in shared["criterion"] + shared["side"]:
        r = rec.get((bench, cell, "cost-based", "default", q))
        if r is None:
            excl[q] = "not run"
        elif r["status"] in ("timeout", "skipped"):
            excl[q] = f"{r['status']} (rss {r.get('max_rss_mb')} MiB)"
        elif over_limit(r):
            excl[q] = f"over the materialize limit ({r['materialize_note']})"
        elif r["status"] != "verified":
            excl[q] = "WRONG"
        elif q in shared["criterion"] and max(r["count_s"] or 0.0, r["build_s"] or 0.0) <= CRIT_MAX_S:
            crit.append(q)
        else:
            side.append(q)
    return {"criterion": crit, "side": side, "excluded": excl, "dropped": None}


def frozen_changes(old: dict, new: dict) -> list[str]:
    """What `new` would change of what `old`, a lower tier's selection, fixed: a reached
    benchmark's cells, its non-empty Criterion and side sets (shared, the index cell's, the
    engines'), and every arm decision. A lower tier has timed them. A benchmark no lower-tier
    probe reached (all of its sets and exclusions empty) is not fixed yet."""
    diffs = []
    for tag, t in old.items():
        for bench, b in t["benches"].items():
            nb = new.get(tag, {}).get("benches", {}).get(bench)
            if nb is None:
                diffs.append(f"{bench}: no longer a benchmark of {tag}")
                continue
            if not any(s["criterion"] or s["side"] or s["excluded"] for s in b["by_opt"].values()):
                continue
            if b["cells"] != nb["cells"]:
                diffs.append(f"{bench}: cells {b['cells']} -> {nb['cells']}")
            pairs = [(o, b["by_opt"][o], nb["by_opt"][o]) for o in b["by_opt"]]
            pairs += [(INDEX, b["index"], nb["index"])]
            pairs += [(e, b["engines"][e], nb["engines"][e]) for e in b["engines"]]
            for what, s, ns in pairs:
                for k in ("criterion", "side"):
                    if s[k] and s[k] != ns[k]:
                        diffs.append(f"{bench} {what} {k}: {s[k]} -> {ns[k]}")
        for key, v in t["arms"].items():
            nv = new[tag]["arms"].get(key)
            if nv is None or nv["keep"] != v["keep"]:
                diffs.append(f"{tag} arm {key}: keep {v['keep']} -> {None if nv is None else nv['keep']}")
    return diffs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", type=int, choices=TIERS, required=True)
    tier = ap.parse_args().tier
    rec = load()
    queries_of = defaultdict(list)
    for (b, _, _, _, q) in rec:
        if q != CALIB and q not in queries_of[b]:
            queries_of[b].append(q)
    out, bad = {}, []
    for tag, benches in WORKLOADS.items():
        t = {"benches": {}, "arms": {}}
        for bench, _ in benches:
            dropped = {c: f"{r['query']} killed under {r['optimiser']} (rss {r.get('max_rss_mb')} MiB)"
                       for (b, c, o, a, q), r in sorted(rec.items())
                       if b == bench and a == "default" and r["status"] == "killed" and c in CELLS}
            kept = [c for c in CELLS if c not in dropped]
            by_opt = {}
            for o in OPTS:
                crit, side, excl, cost = [], [], {}, {}
                for q in queries_of[bench]:
                    worst, why = 0.0, None
                    for c in kept:
                        r = rec.get((bench, c, o, "default", q))
                        if r is None:
                            why = why or f"not run on {c}"
                        elif r["status"] in ("timeout", "killed", "skipped"):
                            why = why or f"{r['status']} on {c} (rss {r.get('max_rss_mb')} MiB)"
                        elif r["status"] != "verified":
                            bad.append((bench, q, o, c, r["status"], r.get("tail", "")[-300:]))
                            why = why or "WRONG"
                        else:
                            worst = max(worst, r["count_s"], r["build_s"] or 0.0)
                    cost[q] = worst
                    if why:
                        excl[q] = why
                    elif worst <= CRIT_MAX_S:
                        crit.append(q)
                    else:
                        side.append(q)
                by_opt[o] = {"criterion": crit, "side": side, "excluded": excl}
                if PILOT:
                    kc = pilot_trim(crit, cost)
                    ks = sorted(side, key=lambda q: (cost[q], q))[:PILOT_SIDE]
                    by_opt[o] = {"criterion": kc, "side": [q for q in side if q in ks],
                                 "excluded": excl,
                                 "trimmed": [q for q in crit + side if q not in kc and q not in ks]}
            cb = by_opt["cost-based"]
            t["benches"][bench] = {"cells": kept, "dropped_cells": dropped, "by_opt": by_opt,
                                   "index": own_sets(rec, bench, cb, bad, INDEX),
                                   "engines": {e: own_sets(rec, bench, cb, bad, e) for e in ENGINES}}
            # Arm guards: every arm probed on this benchmark, under cost-based. The
            # `materialize` guard (the engine phase's `mat` units) also runs on the index
            # cell, over its own Criterion set.
            arms = sorted({(c, a) for (b, c, o, a, _) in rec if b == bench and a != "default"
                           and (c in kept or (c == INDEX and a == "materialize"))})
            for c, a in arms:
                crit = t["benches"][bench]["index"]["criterion"] if c == INDEX else cb["criterion"]
                metrics = ("materialize" if a == "materialize" else "build iteration space"
                           + (" end-to-end" if a in E2E_GUARDS else ""))
                missing, est_s = [], 0.0
                for q in crit:
                    r = rec.get((bench, c, "cost-based", a, q))
                    if r is None or r["status"] in ("timeout", "killed", "skipped"):
                        missing.append(q)
                    elif r["status"] != "verified":
                        bad.append((bench, q, f"cost-based+{a}", c, r["status"], r.get("tail", "")[-300:]))
                        missing.append(q)
                    else:
                        est_s += query_seconds(r, metrics, lazy=a in LAZY_GUARDS)
                keep = not missing and est_s / 60 <= ARM_MAX_MIN
                t["arms"][f"{bench}|{c}|{a}"] = {"keep": keep, "missing": missing,
                                                  "est_step_min": round(est_s / 60, 1)}
            for o, v in by_opt.items():
                print(f"{bench} {o}: {len(v['criterion'])} criterion, {len(v['side'])} side {v['side']}, "
                      f"{len(v['excluded'])} excluded" + (f", cells dropped {dropped}" if dropped else ""))
                for q, why in v["excluded"].items():
                    print(f"  excluded under {o}: {q}: {why}")
            for cell, ix in [(INDEX, t["benches"][bench]["index"]), *t["benches"][bench]["engines"].items()]:
                print(f"{bench} {cell} cost-based: " + (f"DROPPED ({ix['dropped']})" if ix["dropped"] else
                      f"{len(ix['criterion'])} criterion, {len(ix['side'])} side {ix['side']}, "
                      f"{len(ix['excluded'])} excluded"))
                for q, why in ix["excluded"].items():
                    print(f"  {cell} excluded: {q}: {why}")
        for k, v in t["arms"].items():
            if not v["keep"]:
                print(f"  arm dropped {k}: est {v['est_step_min']} min, missing {v['missing']}")
        out[tag] = t
    tot = {f"{tag}/{o}": [sum(len(b["by_opt"][o][k]) for b in v["benches"].values())
                          for k in ("criterion", "side", "excluded")]
           for tag, v in out.items() for o in OPTS}
    tot |= {f"{tag}/{INDEX}": [sum(len(b["index"][k]) for b in v["benches"].values())
                               for k in ("criterion", "side", "excluded")]
            for tag, v in out.items()}
    tot |= {f"{tag}/{e}": [sum(len(b["engines"][e][k]) for b in v["benches"].values())
                           for k in ("criterion", "side", "excluded")]
            for tag, v in out.items() for e in ENGINES}
    print("totals (criterion, side, excluded):", tot)
    if bad:
        print("WRONG COUNTS OR FAILURES:")
        for b in bad:
            print("  ", b)
        return 3
    if tier > 1:
        diffs = frozen_changes(json.loads((RUN / f"queries-t{tier - 1}.json").read_text()), out)
        if diffs:
            print(f"TIER {tier} WOULD MOVE SETS A LOWER TIER HAS TIMED (nothing written):")
            for d in diffs:
                print("  ", d)
            return 4
    text = json.dumps(out, indent=2) + "\n"
    (RUN / f"queries-t{tier}.json").write_text(text)
    (RUN / "queries.json").write_text(text)  # the latest tier's: stage.py, make_plan.py, review.py
    if tier == 1:
        ks = ksweep_select(rec, out, K_QUERIES)
        (RUN / "ksweep.json").write_text(json.dumps(ks, indent=2) + "\n")
        print(f"K sweep: {len(ks['entries'])} queries, {len(ks['rejected'])} rejected")
        for e in ks["entries"]:
            print(f"  {e['bench']} {e['query']}: cells {e['cells']}, K {e['ks']}"
                  + (f" (linked from {e['linked_from']})" if e["linked_from"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
