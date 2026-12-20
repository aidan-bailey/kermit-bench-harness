"""Writes plan.tsv: one step per line, in run order.

    python3 -I scripts/make_plan.py --part <t1|t2|t2r3|t3> > plan-<part>.tsv

Columns: id, phase, bench, query ("-" = all), cell, optimiser, metrics (space-separated, or
`side`), replicate, arm, flags ("-" = none), est_min. The bench is the per-optimiser
derived benchmark (`<name>-cb`, `<name>-cb-side`, one per optimiser of sweep.OPTS, which
holds only cost-based since 2026-11-18; select_queries.py's
amendment 2), so a step runs exactly that optimiser's set. The id names the step's report and
log; its `--name` is the short `s<seq>` (Criterion truncates directory names at 64 bytes,
and `bench run` refuses groups that clash there), so every step has its own Criterion
directory (#98).

The tiers (the user, 2026-11-18; sweep.unit_tier): `make_plan.py --part <part>` prints one
part of sweep.PLAN_PARTS, the steps whose unit is in that part's tier, in the order below:
`t1`, `t2` (replicate 2, then tier 2's once-only units), `t2r3` (replicate 3) and `t3`.
chain.sh runs the scale stages and the thread curve between `t2` and `t2r3`. Ids start with
the part (`t1_0001-…`): run_bench.sh names a step's Criterion group `s<id up to its first
dash>`, which must stay unique across the parts. The K sweep's steps (ksweep.json, phase
`k-r<n>`) are one `end-to-end` step per (benchmark, query, cell, K), arm `k<K>`, flags
`--queries-per-build K`; one estimated over sweep.K_STEP_MAX_MIN is left out and listed in
ksweep-dropped-<part>.tsv (benchmark, query, cell, K, estimate, replicate), which review.py
reports.

    python3 -I scripts/make_plan.py --part t1 > plan-t1.tsv

Every step runs every structure's default Layouts and build unless its arm says otherwise,
with Criterion 20 samples / 1 s / 1 s for the time metrics, and `--verify`.

- sanity: triangle, every cell x optimiser, build + iteration + space.
- Replicates 1-3 (phases r1, r2, r3): every benchmark's Criterion set under each
  optimiser of sweep.OPTS (cost-based only since 2026-11-18) on every cell, build + iteration
  + space. The cost-based block also runs the
  arms, per REPS:
  - WatDiv's (replicates 1-2) and LUBM's iteration arms: seek, HashTrie Layouts, sizing,
    presized;
  - H2O's build-mode and Layout arms;
  - on every workload, the `al` arm (ALL_LEVELS: HashTrie `--ds-layout-levels all`, a level
    per column, against the hash cell's `keys` default, #116), at that workload's arm
    replicates. SNAP and JOB have no other arm.
- The paper unit (sweep.PAPER, the user, 2026-11-17: the closest-to-paper HashTrie
  configuration, `pp16`; the pilot's `pp8`): under cost-based, on every workload, in every replicate its
  workload runs (not only the arm replicates), as one more unit in the rotation. On R-MAT
  the paper's ablation (sweep.PAPER_ABLATION: `pp16-le`, lazy expansion off, and
  `pp16-le-sp`, pruning off as well) joins it.
- `end-to-end` (sweep.E2E_GUARDS): the units with lazy expansion (`lz`, the paper unit) and
  the ablation's steps measure it beside `build iteration space`, since lazy expansion
  moves child building from `build` into `iteration`.
- The index cell (sweep.INDEX, the binary hash join; the user, 2026-11-03): under
  cost-based, in every replicate its workload runs (not only the arm replicates), as one
  more unit in the rotation, on its own Criterion set (`<name>-cb-index`). Its side set
  (`<name>-cb-index-side`) joins each replicate's side timing.
- Each replicate ends with its side timing (phase side-r<n>): one `bench probe` per (side
  benchmark, cell, optimiser).
- extra: none. LUBM's replicates 4-5 were dropped with its demotion (the user, 2026-11-10).
- Replicates per workload (REPS; the user, 2026-10-25): WatDiv and LUBM 3 (plus LUBM's
  extra); JOB, H2O and SNAP 1, with their arms and side timing.
- Oxford (`ox`, the user, 2026-11-05: the thesis's scale and skew axes): 12 benchmarks
  (uniform and zipf, s1-s6), 3 replicates like WatDiv and LUBM (short queries, small
  effects), every cell, and only the `keys` arm, in every replicate. Demoted to 1 replicate
  on 2026-11-10 (REPS).
- R-MAT (`rmat`, the user, 2026-11-12: the scale and skew workload that supersedes Oxford):
  the nine grid benchmarks, 3 replicates (REPS), every cell, and only the `keys` arm, in
  every replicate. Its Criterion sets hold the queries at most CRIT_MAX_S on every cell;
  the rest (scale 20, Graph500's 4-cycle and clique queries) are side-set single runs.
- Space is in every step: under report v6 it is exact, read off the describe step's build
  at no cost. Replicates must agree on it, and so must a build-mode arm and its default
  (the BuildMode rule pins contents and capacities). The 2026-10-24 sweep measured space
  through Criterion, in replicate 1 only.
The optimiser order alternates per replicate, and the workload, benchmark and unit orders
rotate and alternate direction, so drift never favours one cell or arm. Replicates are
outermost, so the deadline guard cuts the last replicate first.

- The engine phase (phases `engines` and `side-engines`, after side-r1; the user,
  2026-11-05: option A, every engine pair measured directly), once, cost-based, on every
  benchmark with a cost-based Criterion set:
  - every kermit cell measures what the engines are compared on, as two units
    (sweep.KERMIT_ENGINE_UNITS): `e2e` (`end-to-end planning`, DuckDB's pair) and `mat`
    (`materialize`, Nemo's pair, guarded by the prescreen's `materialize` probe), the
    shared cells on the shared Criterion set and the index cell on its own;
  - DuckDB (`end-to-end planning`) and Nemo (`build materialize space`) on their own sets
    (`<name>-cb-duckdb`, `<name>-cb-nemo`). `planning` (report v9, KERMI-19) is each side's
    query from text to plan, which neither side's `end_to_end` holds, so analyse.py can
    compare `end_to_end` and `end_to_end + planning`. The first thesis sweep (v8) measured
    `end-to-end` alone;
  - its side timing: `bench probe` with `--materialize` for every kermit cell's side set
    (arm `mat`) and for Nemo, and without it for DuckDB.
  `build`, `iteration` and `space` of the kermit cells, which Nemo's are compared with too,
  are the replicates' own. Placed after replicate 1, the phase comes before r2 and r3 in
  the deadline guard's order.

Estimates: per query, sweep.query_seconds (the measure layer's costs, from the prescreen's
single-run build and count and the describe step's interval), plus the benchmark's calib
interval (start, load, planning) per step, times 1.1. The seek arms run iteration only
(ITER_ONLY_ARMS). A `mat` unit is estimated from its `materialize` guard, and Nemo's
materialize runs on a fresh build per sample (it changes the built state). A side step's
query whose guard timed out or was killed has no times to estimate from: it is kept, since
the step runs every side-set query, and costs its watchdog (sweep.watchdog_s).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sweep import (CALIB, E2E_GUARDS, ENGINES, INDEX, K_STEP_MAX_MIN, KERMIT_ENGINE_UNITS,  # noqa: E402
                   LAZY_GUARDS, OPT_SHORT, OPTS, PAPER, PAPER_ABLATION, PILOT, PLAN_PARTS, RUN,
                   THREADS, WORKLOADS, is_k_arm, opt_bench, query_seconds, unit_tier, watchdog_s)

RT = "--ds-config root-capacity=tuples"
A2 = "--ds-config root-capacity=tuples,child-capacity=tuples,load-factor=0.8"
# #116's trie levels (the user, 2026-11-02: on every workload). The hash cell runs `keys`
# (sweep.HASH_LEVELS, since 2026-12-10, KERMI-1), so the arm is `all`, a level per column. It
# is guarded on every benchmark, which also checks its answers before anything is timed.
ALL_LEVELS = ("hash", "al", "--ds-layout-levels all")
ITER_ARMS = [  # WatDiv and LUBM, cost-based
    ("tree", "sl", "--ds-layout-seek linear"),
    ("tree", "sb", "--ds-layout-seek binary"),
    ("column", "sl", "--ds-layout-seek linear"),
    ("column", "sb", "--ds-layout-seek binary"),
    ("hash", "pr", "--ds-layout-pruning on"),
    ("hash", "lz", "--ds-layout-expansion lazy"),
    ("hash", "fx", "--ds-layout-hasher fxhash"),
    ("hash", "rt", RT),
    ("hash", "ps8", f"{RT} --ds-build hash-trie=presized:8"),
    ("hash", "a2", A2),
    ALL_LEVELS,
]
H2O_ARMS = [  # build modes and HashTrie Layouts, cost-based
    ("tree", "p8", "--ds-build tree-trie=parallel:8"),
    ("column", "inc", "--ds-build column-trie=incremental"),
    ("hash", "inc", "--ds-build hash-trie=incremental"),
    ("hash", "r8", "--ds-build hash-trie=radix:8"),
    ("hash", "p8", "--ds-build hash-trie=parallel:8"),
    ("hash", "rt", RT),
    ("hash", "ps8", f"{RT} --ds-build hash-trie=presized:8"),
    ("hash", "a2", A2),
    ("hash", "pr", "--ds-layout-pruning on"),
    ("hash", "lz", "--ds-layout-expansion lazy"),
    ("hash", "fx", "--ds-layout-hasher fxhash"),
    ALL_LEVELS,
]
LEVELS_ARMS = [ALL_LEVELS]  # SNAP, JOB, Oxford and R-MAT
# The paper unit on every workload, in every replicate; its ablation on R-MAT (sweep.PAPER,
# the user, 2026-11-17).
PAPER_UNIT = ("hash", PAPER[0], PAPER[2])
PAPER_ABLATION_ARMS = [("hash", arm, flags) for arm, _, flags in PAPER_ABLATION]
# Guard names in the prescreen (probe --arm) for the arms that have one.
GUARD = {("sl", "tree"): "seek-linear", ("sl", "column"): "seek-linear",
         "p8": "parallel8", "inc": "incremental", "r8": "radix8", "rt": "root-tuples",
         "ps8": "presized8", "a2": "alg2", "pr": "pruning-on", "lz": "lazy", "fx": "fxhash",
         "al": "all-levels", "mat": "materialize",
         **{arm: guard for arm, guard, _ in (PAPER, *PAPER_ABLATION)}}


def guard_of(arm, cell):
    return GUARD.get((arm, cell), GUARD.get(arm))
DEFAULTS = [("tree", "default", "-"), ("column", "default", "-"), ("hash", "default", "-")]
TAGS = ["wd", "lubm", "h2o", "snap", "job", "ox", "rmat", "lsqb"]
SHORT = {"wd": "wd", "lubm": "lb", "h2o": "h2o", "snap": "snap"}
# Replicates per workload (the user, 2026-10-25: the hybrid, after A's ~45-50 h): WatDiv and
# LUBM keep 3, since their effects are small and their queries short (LUBM ~1.3x run-to-run
# drift); JOB, H2O and SNAP run once, since their queries take seconds and their headline
# effects are large; a close comparison there gets a targeted re-run with this binary.
# Their arms and side timing follow the same count.
# LUBM demoted to 1 replicate (the user, 2026-11-10): every query's indexes fit the benchmark
# node's 15 MiB L3 (largest 7.1 MiB), so its timings speak to in-cache cost only, and its
# value is its verified counts (the real-data optimiser check), H1's space and named-query
# explanation. Its arms still run, in that one replicate.
# Oxford likewise (the user, 2026-11-10): its indexes fit L3 (s1 under 1 MiB), and R-MAT is to
# supersede it as the scale and skew workload; it stays at 1 replicate as the in-cache
# reference and the fallback until R-MAT lands and reproduces its findings.
# R-MAT (the user, 2026-11-12) takes the 3 replicates Oxford had before its demotion: it is
# the scale and skew workload now, and its Criterion sets are its short queries.
REPS = {"wd": 3, "lubm": 1, "h2o": 1, "snap": 1, "job": 1, "ox": 1, "rmat": 3, "lsqb": 1}
# The seek arms change how a trie is searched, not how it is built: iteration only.
ITER_ONLY_ARMS = {"sl", "sb"}


def rotated(units, r, step=5):
    if not units:
        return units
    k = (r - 1) * step % len(units)
    out = units[k:] + units[:k]
    return out if r % 2 else out[::-1]


def threads_plan() -> int:
    """The pilot's thread curve (`make_plan.py threads > plan-threads.tsv`), after the scale
    probes: the parallel builds of TreeTrie and HashTrie at sweep.THREADS on sw-h2o-1e8,
    beside their serial baselines, `build space` under Criterion, cost-based. The query is
    the one whose HashTrie build was dearest in the scale probe (prescreen/scale.jsonl), so
    the curve times the largest build H2O has. run_bench.sh places each step by its thread
    count (lib.sh `placement_for`). Estimates use the serial build for every N, so they are
    an upper bound."""
    bench = "sw-h2o-1e8-pre"
    rec = {}
    for l in (RUN / "prescreen/scale.jsonl").read_text().splitlines():
        r = json.loads(l)
        if r["bench"] == bench and r["arm"] == "default" and r["status"] == "verified":
            rec[(r["cell"], r["query"])] = r
    q = max((k[1] for k in rec if k[0] == "hash" and k[1] != CALIB),
            key=lambda q: rec[("hash", q)]["build_s"] or 0.0)
    calib = max((r["interval_s"] for k, r in rec.items() if k[1] == CALIB), default=10.0)
    units = [("tree", "default", "-"), ("hash", "default", "-"), ("hash", "rt", RT)]
    for n in THREADS:
        units += [("tree", f"p{n}", f"--ds-build tree-trie=parallel:{n}"),
                  ("hash", f"p{n}", f"--ds-build hash-trie=parallel:{n}"),
                  ("hash", f"ps{n}", f"{RT} --ds-build hash-trie=presized:{n}")]
    for i, (cell, arm, flags) in enumerate(units, 1):
        est = round(1.1 * (calib + query_seconds(rec[(cell, q)], "build space")) / 60 + 0.05, 2)
        sid = f"t{i:03d}-h2o8-cb-{cell}" + ("" if arm == "default" else f"-{arm}") + "-r1"
        print("\t".join(map(str, (sid, "threads", bench, q, cell, "cost-based", "build space", 1,
                                   arm, flags, est))))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", choices=["threads"])
    ap.add_argument("--part", choices=list(PLAN_PARTS))
    a = ap.parse_args()
    if a.mode == "threads":
        return threads_plan()
    if a.part is None:
        ap.error("--part is required (sweep.PLAN_PARTS)")
    want = PLAN_PARTS[a.part]
    # Tier 2's two parts split it by replicate: `t2` holds replicates 1-2, `t2r3` replicate 3.
    reps = {"t2": {1, 2}, "t2r3": {3}}.get(a.part)
    sets = json.loads((RUN / "queries.json").read_text())
    kfile = RUN / "ksweep.json"  # select_queries.py --tier 1 always writes it
    if not kfile.exists():
        sys.exit(f"make_plan: {kfile} is missing: run select_queries.py --tier 1 first")
    ksweep = json.loads(kfile.read_text())
    dropped = []  # K-sweep steps over K_STEP_MAX_MIN: ksweep-dropped-<part>.tsv
    rec = {}
    for l in (RUN / "prescreen/probe.jsonl").read_text().splitlines():
        r = json.loads(l)
        if r["label"] == "pre":
            rec[(r["bench"].removesuffix("-pre"), r["cell"], r["optimiser"], r["arm"], r["query"])] = r

    def bset(tag, bench):
        return sets[tag]["benches"][bench]

    def oset(tag, bench, opt):  # the per-optimiser sets (select_queries.py, amendment 2)
        return bset(tag, bench)["by_opt"][opt]

    def est_min(tag, base, cell, opt, arm, metrics, query="-", k=1):
        if base == "triangle":
            return 0.2
        sets = (bset(tag, base)["index"] if cell == INDEX
                else bset(tag, base)["engines"][cell] if cell in ENGINES else oset(tag, base, opt))
        qs = sets["side" if metrics == "side" else "criterion"] if query == "-" else [query]
        # A probe that fell back to single invocations (a timeout, a kill, a skip) records
        # no calib; take the benchmark's slowest calib on any cell or optimiser instead.
        c = rec.get((base, cell, opt, "default", CALIB))
        calib = c["interval_s"] if c else max(
            (row["interval_s"] for key, row in rec.items() if key[0] == base and key[4] == CALIB),
            default=10.0)
        guard = guard_of(arm, cell)
        s = calib
        for q in qs:
            r = rec[(base, cell, opt, "default", q)]
            if arm != "default" and guard and (base, cell, "cost-based", guard, q) in rec:
                r = rec[(base, cell, "cost-based", guard, q)]
            elif arm in ("sl", "sb"):  # unguarded: 10x linear, 1.5x binary (2026-10-07 WatDiv)
                f = 10 if arm == "sl" else 1.5
                r = {**r, "count_s": f * r["count_s"], "interval_s": r["interval_s"] + (f - 1) * r["count_s"]}
            # A guard row without times, on a side step alone: select_queries.py judges an
            # arm over the Criterion set, and a side step runs every side-set query, so one
            # whose count verified and whose guard timed out (or was killed) arrives here.
            # The step runs it to its watchdog again, which is then its cost.
            if metrics == "side" and r["status"] in ("timeout", "killed", "skipped"):
                s += watchdog_s(base)
                continue
            s += query_seconds(r, metrics, lazy=guard in LAZY_GUARDS, mutates=cell == "nemo", k=k)
        return round(1.1 * s / 60 + 0.05, 2)

    def arm_kept(tag, bench, cell, arm):
        guard = guard_of(arm, cell)
        v = sets[tag]["arms"].get(f"{bench}|{cell}|{guard}")
        return v is None or v["keep"]

    rows = []

    def add(phase, tag, base, cell, opt, metrics, rep, arm, flags, query="-", k=1):
        # This part's tier only: another tier's units may lack the probe rows their estimates
        # read, since that tier's prescreen may not have run yet.
        if unit_tier(tag, cell, arm, rep) != want or (reps is not None and rep not in reps):
            return
        bench = base if base == "triangle" else opt_bench(base, opt, side=metrics == "side", cell=cell)
        est = est_min(tag, base, cell, opt, arm, metrics, query, k)
        if is_k_arm(arm) and est > K_STEP_MAX_MIN:
            dropped.append((base, query, cell, k, est, rep))
            return
        rows.append((phase, tag, bench, base, query, cell, opt, metrics, rep, arm, flags, est))

    for opt in OPTS:
        for cell, arm, flags in DEFAULTS:
            add("sanity", "tri", "triangle", cell, opt, "build iteration space", 1, arm, flags)

    def replicate(r, phase, tags):
        opts = OPTS if r % 2 else OPTS[::-1]
        for opt in opts:
            for tag in rotated(tags, r, 2):
                benches = [b for b, _ in WORKLOADS[tag] if oset(tag, b, opt)["criterion"]]
                for bench in rotated(benches, r, 7):
                    units = list(DEFAULTS)
                    if opt == "cost-based":
                        if tag in ("wd", "lubm") and (tag == "lubm" or r <= 2):
                            units += ITER_ARMS
                        if tag == "h2o":
                            units += H2O_ARMS
                        if tag in ("snap", "job", "ox", "rmat"):
                            units += LEVELS_ARMS
                        units.append(PAPER_UNIT)  # every workload, every replicate it runs
                        if tag == "rmat":
                            units += PAPER_ABLATION_ARMS
                        units = [u for u in units if u[1] == "default" or arm_kept(tag, bench, u[0], u[1])]
                    units = [u for u in units if u[0] in bset(tag, bench)["cells"]]
                    if opt == "cost-based" and bset(tag, bench)["index"]["criterion"]:
                        units.insert(len(DEFAULTS), (INDEX, "default", "-"))
                    for cell, arm, flags in rotated(units, r):
                        m = "iteration space" if arm in ITER_ONLY_ARMS else "build iteration space"
                        if guard_of(arm, cell) in E2E_GUARDS:
                            m += " end-to-end"
                        add(phase, tag, bench, cell, opt, m, r, arm, flags)

    def engine_phase():
        """Once, cost-based: every kermit cell's `e2e` and `mat` units and both engines."""
        opt = "cost-based"
        i = 0  # benchmarks so far, across workloads (most workloads have one)
        for tag in rotated(TAGS, 1, 2):
            benches = [b for b, _ in WORKLOADS[tag] if oset(tag, b, opt)["criterion"]]
            for bench in rotated(benches, 1, 7):
                i += 1
                b = bset(tag, bench)
                units = []
                for cell in [c for c, _, _ in DEFAULTS if c in b["cells"]] + (
                        [INDEX] if b["index"]["criterion"] else []):
                    for arm, metrics in KERMIT_ENGINE_UNITS.items():
                        if arm != "mat" or arm_kept(tag, bench, cell, arm):
                            units.append((cell, arm, metrics))
                units += [(e, "default", m) for e, m in ENGINES.items() if b["engines"][e]["criterion"]]
                # One replicate, so the unit order rotates (and alternates direction) per
                # benchmark instead, and drift never favours an engine or a kermit cell.
                for cell, arm, metrics in rotated(units, i, 3):  # 3: coprime with the 10 units
                    add("engines", tag, bench, cell, opt, metrics, 1, arm, "-")
        for tag in rotated(TAGS, 1, 2):
            for bench, _ in WORKLOADS[tag]:
                b = bset(tag, bench)
                cells = [c for c, _, _ in DEFAULTS if oset(tag, bench, opt)["side"] and c in b["cells"]]
                if b["index"]["side"]:
                    cells.append(INDEX)
                for cell in cells:  # the side set's materialize (single runs), Nemo's pair
                    if arm_kept(tag, bench, cell, "mat"):
                        add("side-engines", tag, bench, cell, opt, "side", 1, "mat", "--materialize")
                for e in ENGINES:
                    if b["engines"][e]["side"]:
                        add("side-engines", tag, bench, e, opt, "side", 1, "default",
                            "--materialize" if e == "nemo" else "-")

    def ksweep_steps(r):
        """The K sweep (ksweep.json; spec section 3): one `end-to-end` step per (benchmark,
        query, cell, K), `--queries-per-build K`, on the shared Criterion set (the index
        cell's own on the index cell), in every replicate its workload runs."""
        for e in rotated([e for e in ksweep["entries"] if r <= REPS[e["tag"]]], r, 1):
            for cell in rotated(e["cells"], r, 1):
                for k in e["ks"]:
                    add(f"k-r{r}", e["tag"], e["bench"], cell, "cost-based", "end-to-end", r,
                        f"k{k}", f"--queries-per-build {k}", query=e["query"], k=k)

    # The pilot runs replicate 1 only (with its side timing and the engine phase), and no
    # LUBM extra replicates.
    for r in ((1,) if PILOT else (1, 2, 3)):
        replicate(r, f"r{r}", [t for t in TAGS if r <= REPS[t]])
        for tag in [t for t in TAGS if r <= REPS[t]]:
            for bench, _ in WORKLOADS[tag]:
                for opt in (OPTS if r % 2 else OPTS[::-1]):
                    cells = [c for c, _, _ in rotated(DEFAULTS, r, 1)
                             if oset(tag, bench, opt)["side"] and c in bset(tag, bench)["cells"]]
                    if opt == "cost-based" and bset(tag, bench)["index"]["side"]:
                        cells.append(INDEX)
                    for cell in cells:
                        add(f"side-r{r}", tag, bench, cell, opt, "side", r, "default", "-")
        ksweep_steps(r)
        if r == 1:
            engine_phase()
    for r in ():  # LUBM's extra replicates 4-5, dropped 2026-11-10 (REPS)
        replicate(r, "extra", ["lubm"])

    # Tier 2 runs in two parts (sweep.PLAN_PARTS, split in add()): `t2` is replicate 2, then
    # the once-only units (replicate 1's); `t2r3` is replicate 3, which the deadline cuts first.
    if a.part == "t2":
        rows.sort(key=lambda row: row[8] != 2)  # stable: replicate 2, then replicate 1
    (RUN / f"ksweep-dropped-{a.part}.tsv").write_text(
        "".join("\t".join(map(str, d)) + "\n" for d in dropped))
    for i, row in enumerate(rows, 1):
        phase, tag, bench, base, query, cell, opt, metrics, rep, arm, flags, est = row
        short = SHORT.get(tag) or ("tri" if tag == "tri" else "j" + base.removeprefix("sw-job-"))
        if tag == "snap":
            short = "sa" if "amazon" in base else "sd"
        if tag == "h2o" and "sorted" in base:
            short = "h2os"
        if tag == "ox":  # sw-ox-uniform-s3 -> ou3, sw-ox-zipf-s6 -> oz6
            short = "o" + ("u" if "uniform" in base else "z") + base.removeprefix("sw-ox-").split("-s")[1]
        if tag == "rmat":  # sw-rmat-graph500-s14 -> rg14, sw-rmat-mild-s20 -> rm20
            skew, n = base.removeprefix("sw-rmat-").split("-s")
            short = "r" + skew[0] + n
        if tag == "lsqb":  # sw-lsqb-sf01 -> l01, sw-lsqb-sf10 -> l10
            short = "l" + base.removeprefix("sw-lsqb-sf")
        if metrics == "side":
            short += "s"
        arm_part = "" if arm == "default" else f"-{arm}"
        sid = f"{a.part}_{i:04d}-{short}-{OPT_SHORT[opt]}-{cell}{arm_part}-r{rep}"
        print("\t".join(map(str, (sid, phase, bench, query, cell, opt, metrics, rep, arm, flags, est))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
