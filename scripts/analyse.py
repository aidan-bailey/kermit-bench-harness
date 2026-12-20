"""Numbers from the steps finished so far. It uses no pandas, so it can run beside the
timed steps; run it niced.
- Times: Criterion's per-function median (kermit-lab's `median_ns`), then the median over
  replicates.
- Space: the report's exact `space` value (report v6 and later), the same in every
  replicate.
- Cells and arms compare by geomean over the queries every compared unit has. Sets are per
  optimiser (select_queries.py, amendment 2), so optimisers compare that way too. Since
  2026-11-18 cost-based is the only one (sweep.OPTS), so there is no optimiser ratio.
- The index cell (sweep.INDEX, the binary hash join, cost-based only) has a table of its
  own against the shared cells, over the queries all four have; the shared cells' tables
  are unchanged by it. Its excluded queries (timed out where the shared cells did not) are
  listed per workload.
- The external engines (the engine phase: cost-based, once) get a table per workload on
  like-for-like pairs only: DuckDB's `end_to_end` against every kermit cell's `e2e` unit,
  Nemo's `build` and `space` against the replicates' default units, and its `materialize`
  against the `mat` units; plus the queries each engine was excluded from. Their `plan` is
  the shared cells' V and is checked with it. From report v9 on (the second thesis sweep,
  KERMI-19) DuckDB's and the `e2e` units' steps also measure `planning`, which neither
  side's `end_to_end` holds, and a second table per workload sets DuckDB against each cell
  without planning and with each side's added (query in, answers out), with the fastest of
  the five both ways and `planning` per unit (duckdb_rerun.tables' layout).
- The `al` arm (HashTrie `--ds-layout-levels all`) reads against the hash cell's default,
  `keys` since 2026-12-10 (sweep.HASH_LEVELS): its ratio is `all` / `keys`. The pilot ran
  the reverse, a `ky` arm against an `all` default.
- The paper unit (sweep.PAPER, `pp16`; the pilot's `pp8`) is an arm like any other in the arm tables. The units
  that also measure `end_to_end` (sweep.E2E_GUARDS: `lz`, the paper unit and its ablation)
  get a table per workload against the engine phase's `e2e` unit, the default Layouts on
  the same metric. On R-MAT the paper's ablation (sweep.PAPER_ABLATION) gets a table of
  each step against the paper unit, per metric, in the shape of TUM-I2082's Table 6. The
  paper unit is not a build-mode arm: its Layouts change the trie, so its space differs.
- JOB's 33 templates pool into one workload (`job`), as do H2O's and SNAP's benchmarks.
- Oxford (`ox`) pools too, and also gets its own tables (the thesis's §6.4 scaling and §6.5
  skew): per cell, each query shape's median at s1-s6 per distribution, zipf / uniform at
  matched scale, and ColumnTrie / TreeTrie per distribution (H4a). A query in the side set
  shows `-` there (the side table at the end has its single runs).
- R-MAT (`rmat`, the user, 2026-11-12: the scale and skew workload that supersedes Oxford)
  pools too, and gets the same view over its grid: per cell, each query's median by scale
  per skew, and ColumnTrie / TreeTrie per skew. Its large points are side-set single runs.
- The four cells by query shape (KERMI-1, 2026-12-09): per workload, each query is acyclic or
  cyclic by GYO reduction of its body, read from the staged benchmark YAMLs
  (`cache/kermit/benchmarks/*/benchmark.yml`, which the bring-back must include); `iteration`,
  `build`, `space` and the `e2e` units' `end_to_end` as geomean ratios to TreeTrie over the
  queries all four have, per shape. Pooled, the index cell's wins on acyclic queries and its
  losses on cyclic ones mostly measure a workload's mix of shapes.
- The four cells per answer (KERMI-1, 2026-12-10): per workload, `iteration` divided by the
  query's answer rows (the report's `answer_rows`), for the queries with at least
  `ANSWERS_MIN` answers that all four have, with each query's shape. Shape does not decide
  the winner on its own: on an answer-heavy cyclic query (Oxford's triangle, whose private
  variables multiply each triangle's answers) nearly every intermediate row becomes an answer
  and the binary hash join wins on its cheaper loop per answer, while on a graph triangle its
  intermediate edge pairs outnumber the answers many times and it loses.
- the tiers (2026-11-18): steps planned, done and skipped by the deadline per plan part; the
  K sweep (ksweep.json: per pair, K* from the prescreen and from the phases, the measured
  crossover and their ratio, and the pairs where one cell won both phases); WatDiv under
  cardinality against cost-based (prescreen/cardinality.jsonl, single runs); LSQB as a
  workload (`--tag lsqb`).
- The thread curve (KERMI-7; with `h2o` in `--tag`): from plan-threads.tsv's own steps, H2O
  1e8 q5's build per build mode (TreeTrie and HashTrie `parallel:N`, HashTrie `presized:N`)
  at each N of sweep.THREADS, against its serial unit (the default build, or `rt` for
  presized:N), and its space across N (a build mode must reproduce its unit's). Its steps
  join no other table and no schema count.
- Integrity checks, which reports from v6 on make free:
  - every report and verified probe row at the run's schema, the version most of its rows
    have: v8 for the first thesis sweep, `sweep.SCHEMA` (v9) for a sweep at this harness.
    Every step runs one binary, so a row at another version came from another binary: a v7
    row is metric-compatible with v8 (v8 changed no metric) but was built from older code
    and an older toolchain, a v6 `iteration` includes the join's per-query setup, and a v8
    DuckDB time includes a copy and planning that v9's does not, so none may join a median
    of a later version;
  - one plan per (optimiser, query) across cells, arms and replicates (the planner reads
    the catalog, never the structure); the index cell's `plan` is the reordered plan V'
    (`ProbeKeys`), so its plans are checked apart, one per (optimiser, query) as well;
  - one space per unit across replicates;
  - a build-mode arm's space equals its base unit's, since the BuildMode rule pins contents
    and capacities.
- The over-limit re-run (KERMI-3, the user, 2026-12-16, option A): the materialize runs the
  sweep's limit skipped, measured once each in a run dir of its own (over_limit.py), read
  from `OVERLIMIT_RUN`, by default the run dir's sibling `<run>-overlimit` when it exists. Each
  workload it covers gets a table of its own after the engine tables, and an engine's
  exclusion it measured says so. Its single runs never join a Criterion median or a geomean.

- The DuckDB re-run (KERMI-18, the user, 2026-12-20): at v8 DuckDB's timed `build` copies every
  index's rows and prepares its statement, so the first sweep's DuckDB times are too high, and
  its table says so (a v9 run's does not). The re-run (duckdb_rerun.py) measured DuckDB and the kermit cells'
  `end_to_end` again with a v9 binary, with `planning` as a metric of its own, in a run dir of
  its own, read from `DUCKDB_RUN`, by default the run dir's sibling `<run>-duckdb` when it
  exists. Each workload it covers gets a table after the engine tables: DuckDB against each
  cell without planning and with it added on both sides. Its side rows follow the sweep's.
  None of it joins a median or a geomean of the sweep's.

    nice -n 19 python3 -I scripts/analyse.py [--tag wd,lubm,...]
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import os
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sweep import (BENCH_DIR, CELLS, ENGINES, INDEX, OPTS, PAPER, PAPER_ABLATION, PILOT, PLAN_PARTS, RUN,  # noqa: E402
                   SAMPLES, SCHEMA, THREADS, WORKLOAD_TIER, base_bench, is_k_arm, tag_of)
import duckdb_rerun  # noqa: E402
import over_limit  # noqa: E402

# The over-limit re-run's outcome, {} without one (the docstring's last bullet).
OL_RUN = Path(os.environ.get("OVERLIMIT_RUN", RUN.parent / f"{RUN.name}-overlimit"))
over_limit_rows = over_limit.results(OL_RUN) if OL_RUN.is_dir() else {}
# The DuckDB re-run's outcome, None without one (the docstring's last bullet).
DR_RUN = Path(os.environ.get("DUCKDB_RUN", RUN.parent / f"{RUN.name}-duckdb"))
rerun = duckdb_rerun.load(DR_RUN) if (DR_RUN / duckdb_rerun.PLAN).exists() else None  # planned, at least

ap = argparse.ArgumentParser()
ap.add_argument("--tag", default="wd,lubm,h2o,snap,job,ox,rmat,lsqb")
tags = ap.parse_args().tag.split(",")
if PILOT:  # the user, 2026-11-10: pilot numbers are preliminary, and say so wherever they go
    print(f"PILOT, PRELIMINARY: {RUN.name}, one replicate, Criterion {SAMPLES} samples, at most "
          "three queries per set; probe rows are verified single runs. Not the thesis sweep.\n")

# The tiers' plan parts (sweep.PLAN_PARTS); a run from before them has plan.tsv.
plan_files = [RUN / f"plan-{p}.tsv" for p in PLAN_PARTS if (RUN / f"plan-{p}.tsv").exists()]
plan = {f[0]: f for pf in (plan_files or [RUN / "plan.tsv"])
        for f in (l.rstrip("\n").split("\t") for l in pf.open())}
crit = {}  # (group_id, function_id) -> Criterion median (ns)
for bj in (RUN / "criterion").glob("*/*/new/benchmark.json"):
    b = json.loads(bj.read_text())
    est = json.loads((bj.parent / "estimates.json").read_text())
    crit[(b["group_id"], b["function_id"])] = est["median"]["point_estimate"]

vals = collections.defaultdict(list)  # (metric, tag, cell, opt, arm, bench/query) -> [per rep]
answers = {}  # bench/query -> answer rows (verified, so the same on every cell)
plans = collections.defaultdict(set)  # (tag, opt, bench/query, V or V') -> plans seen
schemas = collections.Counter()  # schema_version -> reports and verified probe rows at it
steps_ok = 0
for rp in sorted((RUN / "reports").glob("*.json")):
    sid = rp.stem
    if sid not in plan:
        continue
    log = RUN / "logs/steps" / f"{sid}.log"
    if not log.exists() or not log.read_text().rstrip().splitlines()[-1].startswith("END rc=0"):
        continue
    _, phase, bench, query, cell, opt, metrics, rep, arm, flags, est = plan[sid]
    if bench == "triangle":
        continue
    steps_ok += 1
    tag = tag_of(bench)
    for r in json.loads(rp.read_text()):
        schemas[r.get("schema_version")] += 1
        q = f"{base_bench(bench).removeprefix('sw-')}/{r['axes']['query']}"
        if r["axes"].get("answer_rows") is not None:
            answers[q] = r["axes"]["answer_rows"]
        for g in r["criterion_groups"]:
            v = crit.get((g["group"], g["function"]))
            if v is not None:
                vals[(g["function"], tag, cell, opt, arm, q)].append(v)
        for e in r["values"]:
            if e["metric"] == "space":
                vals[("space", tag, cell, opt, arm, q)].append(e["value"])
        plans[(tag, opt, q, "V'" if cell == INDEX else "V")].add(r["axes"]["plan"])

# The probes' plans join the check: the prescreen ran every query on every cell under every
# optimiser of sweep.OPTS, and the side steps run the queries Criterion does not.
for jsonl in (RUN / "prescreen/probe.jsonl", RUN / "side/probe.jsonl"):
    if jsonl.exists():
        for l in jsonl.read_text().splitlines():
            r = json.loads(l)
            if r["status"] == "verified" and r["query"] != "calib" and r["bench"] != "triangle":
                q = f"{base_bench(r['bench']).removeprefix('sw-')}/{r['query']}"
                plans[(tag_of(r["bench"]), r["optimiser"], q, "V'" if r["cell"] == INDEX else "V")].add(r["plan"])
                schemas[r.get("schema_version")] += 1

med = {k: statistics.median(v) for k, v in vals.items()}
reps = {k: len(v) for k, v in vals.items()}
# A build mode's base unit: the arm whose contents and capacities it must reproduce.
BUILD_MODE_BASE = {"p8": "default", "inc": "default", "r8": "default", "ps8": "rt"}
# Below this many answers a query's time per answer is mostly the join's fixed costs (setup,
# probes that find nothing), so the per-answer table leaves it out.
ANSWERS_MIN = 100_000


def gm(xs):
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else float("nan")


def ft(ns):
    return f"{ns / 1e3:.1f} µs" if ns < 1e6 else f"{ns / 1e6:.2f} ms" if ns < 1e9 else f"{ns / 1e9:.2f} s"


def fb(b):
    return f"{b / 2**20:.1f} MiB"


def shared(metric, tag, units):
    qs = None
    for cell, opt, arm in units:
        have = {k[5] for k in med if k[:5] == (metric, tag, cell, opt, arm)}
        qs = have if qs is None else qs & have
    return sorted(qs or [])


def listed(items, limit=10):
    return "".join(f"\n  {x}" for x in items[:limit]) + (f"\n  ... {len(items) - limit} more" if len(items) > limit else "")


def gyo_shape(rule: str) -> str:
    """"acyclic" or "cyclic": the GYO reduction of a Datalog rule's body. It drops every
    variable that occurs in one atom only, and every atom whose variables another atom covers,
    until neither applies; the body is (alpha-)acyclic iff at most one atom is left. Variables
    start with an uppercase letter (kermit-parser); constants and `_` join nothing."""
    edges = [{t for t in (a.strip() for a in args.split(",")) if t[:1].isupper()}
             for args in re.findall(r"\(([^()]*)\)", rule.split(":-", 1)[1])]
    changed = True
    while changed:
        changed = False
        count = collections.Counter(v for e in edges for v in e)
        for e in edges:
            if lone := {v for v in e if count[v] == 1}:
                e -= lone
                changed = True
        for i, e in enumerate(edges):
            if any(j != i and e <= f for j, f in enumerate(edges)):
                del edges[i]
                changed = True
                break
    return "acyclic" if len(edges) <= 1 else "cyclic"


def query_shapes() -> dict[str, str]:
    """`<bench>/<query>` (the `vals` key) -> its gyo_shape, from the staged benchmark YAMLs.
    stage.py writes them with yaml.safe_dump; this reads the `queries:` entries of that output
    (a plain scalar, folded onto deeper-indented lines) without PyYAML, which the dev host's
    python3 lacks."""
    shapes = {}
    for yml in sorted(BENCH_DIR.glob("sw-*/benchmark.yml")):
        bench = base_bench(yml.parent.name).removeprefix("sw-")
        lines, name, in_queries = yml.read_text().splitlines(), None, False
        for i, line in enumerate(lines):
            in_queries = in_queries or line == "queries:"
            if not in_queries:
                continue
            if m := re.match(r"- name: (\S+)$", line):
                name = m[1]
            elif (m := re.match(r"(\s+)query: (.*)$", line)) and name:
                rule = m[2]
                for nxt in lines[i + 1:]:
                    if len(nxt) - len(nxt.lstrip()) <= len(m[1]):
                        break
                    rule += " " + nxt.strip()
                shapes[f"{bench}/{name}"] = gyo_shape(rule)
    return shapes


shapes = query_shapes()


print(f"{steps_ok} finished steps")
for p in PLAN_PARTS:
    pf = RUN / f"plan-{p}.tsv"
    if pf.exists():
        ids = [l.split("\t", 1)[0] for l in pf.read_text().splitlines() if l]
        done = sum(1 for i in ids if (lg := RUN / "logs/steps" / f"{i}.log").exists()
                   and lg.read_text().rstrip().splitlines()[-1].startswith("END rc=0"))
        out = RUN / f"logs/run_bench-{p}.out"
        skipped = sum(l.startswith("DEADLINE_SKIP") for l in out.read_text().splitlines()) if out.exists() else 0
        print(f"tier {PLAN_PARTS[p]} ({p}): {done} of {len(ids)} steps done, {skipped} skipped by the deadline, "
              f"{len(ids) - done - skipped} failed, killed, timed out or not reached")
# The schema this run's binary writes: the one most of its rows have, so the first thesis sweep
# (v8) reads as it ran and the second (v9, sweep.SCHEMA) is checked against v9. Every step runs
# one binary, so a row at another version is the outlier.
run_schema = schemas.most_common(1)[0][0] if schemas else SCHEMA
off = {v: n for v, n in schemas.items() if v != run_schema}
print(f"schema: {sum(schemas.values())} reports and probe rows, {sum(off.values())} not at "
      f"v{run_schema}" + (f" {off}: NOT from this sweep's binary, so not comparable with its numbers"
                           if off else ""))
if rerun:
    print("\n".join(duckdb_rerun.header(DR_RUN, rerun)))
multi = sorted((k, sorted(v)) for k, v in plans.items() if len(v) > 1)
n_vp = sum(k[3] == "V'" for k in plans)
print(f"plans: {len(plans)} (optimiser, query) pairs ({n_vp} of them "
      f"the {INDEX} cell's V', checked apart), {len(multi)} with more than one plan "
      "across cells, arms and replicates" + listed(multi))
space_units = [k for k in vals if k[0] == "space"]
uneven = sorted((k[1:], sorted(set(vals[k]))) for k in space_units if len(set(vals[k])) > 1)
print(f"space: {len(space_units)} units, {len(uneven)} that differ across replicates" + listed(uneven))
modes = [k for k in space_units if k[4] in BUILD_MODE_BASE]
mode_diff = sorted((k[1:], med[k], med[("space", *k[1:4], BUILD_MODE_BASE[k[4]], k[5])])
                   for k in modes if med.get(("space", *k[1:4], BUILD_MODE_BASE[k[4]], k[5]), med[k]) != med[k])
print(f"build-mode space: {len(modes)} arm units, {len(mode_diff)} differing from their base unit "
      "(arm bytes, base bytes)" + listed(mode_diff))
for tag in tags:
    for metric in ("iteration", "build", "space"):
        f = fb if metric == "space" else ft
        # Per optimiser: the queries every cell has under it (partial runs report what exists).
        opts = [o for o in OPTS if shared(metric, tag, [(c, o, "default") for c in CELLS])]
        if not opts:
            continue
        print(f"\n=== {tag} (tier {WORKLOAD_TIER[tag]}): {metric}, default layouts")
        for opt in opts:
            qs = shared(metric, tag, [(c, opt, "default") for c in CELLS])
            row = []
            for cell in CELLS:
                v = [med[(metric, tag, cell, opt, "default", q)] for q in qs]
                n = min(reps[(metric, tag, cell, opt, "default", q)] for q in qs)
                row.append(f"gm {f(gm(v))} / sum {f(sum(v))} ({n}r)")
            print(f"  {opt:12} ({len(qs)} q)" + "".join(f"  {x:>34}" for x in row))
            base = {c: [med[(metric, tag, c, opt, "default", q)] for q in qs] for c in CELLS}
            print(f"    geomean ratio to TreeTrie: "
                  + ", ".join(f"{c} {gm([x / y for x, y in zip(base[c], base['tree'])]):.2f}" for c in CELLS))
            if metric == "iteration":
                wins = collections.Counter(min(CELLS, key=lambda c: med[(metric, tag, c, opt, "default", q)]) for q in qs)
                print(f"    fastest cell per query: {dict(wins)}")
        arms = sorted({(k[2], k[4]) for k in med if k[0] == metric and k[1] == tag and k[4] != "default"})
        if arms:
            print(f"  arms (cost-based; arm / default, geomean over shared queries):")
        for cell, arm in arms:
            sq = [k[5] for k in med if k[:5] == (metric, tag, cell, "cost-based", arm)
                  and (metric, tag, cell, "cost-based", "default", k[5]) in med]
            if not sq:
                continue
            r = [med[(metric, tag, cell, "cost-based", arm, q)] / med[(metric, tag, cell, "cost-based", "default", q)] for q in sq]
            n = min(reps[(metric, tag, cell, "cost-based", arm, q)] for q in sq)
            print(f"    {cell:7} {arm:5} {gm(r):6.2f}x  (min {min(r):.2f}, max {max(r):.2f}; {len(sq)} q, {n}r)")
        # The binary hash join against the shared cells, over the queries all four have.
        four = [*CELLS, INDEX]
        qs = shared(metric, tag, [(c, "cost-based", "default") for c in four])
        if qs:
            ix = [med[(metric, tag, INDEX, "cost-based", "default", q)] for q in qs]
            n = min(reps[(metric, tag, INDEX, "cost-based", "default", q)] for q in qs)
            print(f"  {INDEX} (binary hash join), cost-based ({len(qs)} q): gm {f(gm(ix))} / sum {f(sum(ix))} ({n}r)")
            for c in CELLS:
                r = [x / med[(metric, tag, c, "cost-based", "default", q)] for x, q in zip(ix, qs)]
                print(f"    {INDEX} / {c:7} {gm(r):7.2f}x  (min {min(r):.2f}, max {max(r):.2f})")
            if metric == "iteration":
                wins = collections.Counter(min(four, key=lambda c: med[(metric, tag, c, "cost-based", "default", q)]) for q in qs)
                print(f"    fastest of the four per query: {dict(wins)}")
    # The four cells by query shape (query_shapes): a cyclic query is where a worst-case
    # optimal join can beat every binary plan, so each shape gets its own ratios.
    four, lines = [*CELLS, INDEX], []
    for shape in ("acyclic", "cyclic"):
        for metric, arm in (("iteration", "default"), ("build", "default"), ("space", "default"),
                            ("end_to_end", "e2e")):
            qs = [q for q in shared(metric, tag, [(c, "cost-based", arm) for c in four]) if shapes.get(q) == shape]
            if not qs:
                continue
            unit = lambda c, q: med[(metric, tag, c, "cost-based", arm, q)]  # noqa: E731
            r = {c: gm([unit(c, q) / unit("tree", q) for q in qs]) for c in four}
            least = collections.Counter(min(four, key=lambda c: unit(c, q)) for q in qs)
            lines.append(f"  {shape:8} {metric:10} ({len(qs):3} q)  " + "  ".join(f"{c} {r[c]:5.2f}" for c in four)
                         + f"   least per query: {dict(least)}")
    unknown = sorted({k[5] for k in med if k[1] == tag and k[5] not in shapes})
    if lines or unknown:
        print(f"\n=== {tag}: by query shape (GYO on the body), cost-based, default layouts "
              "(`end_to_end`: the `e2e` units); geomean ratio to TreeTrie over the queries all four have")
        print("\n".join(lines))
        if unknown:
            print(f"  shape unknown (no staged benchmark.yml; bring back cache/kermit/benchmarks/*/benchmark.yml): "
                  f"{len(unknown)} q" + listed(unknown))
    # The four cells per answer (ANSWERS_MIN): what a cell pays per answer it finds, which
    # explains the queries where shape alone gets the winner wrong.
    qs = [q for q in shared("iteration", tag, [(c, "cost-based", "default") for c in four])
          if answers.get(q, 0) >= ANSWERS_MIN]
    if qs:
        per = {q: {c: med[("iteration", tag, c, "cost-based", "default", q)] / answers[q] for c in four} for q in qs}
        print(f"\n=== {tag}: iteration per answer (ns), cost-based, default layouts; queries with at least "
              f"{ANSWERS_MIN:,} answers that all four have")
        for q in qs:
            print(f"  {q:34} {shapes.get(q, '?'):8} {answers[q]:>14,}  "
                  + "  ".join(f"{c} {per[q][c]:7.1f}" for c in four) + f"   least: {min(four, key=per[q].get)}")
        for shape in ("acyclic", "cyclic"):
            sq = [q for q in qs if shapes.get(q) == shape]
            if sq:
                print(f"  {shape:8} geomean ({len(sq)} q)  " + "  ".join(f"{c} {gm([per[q][c] for q in sq]):7.1f}" for c in four))
    # The units with lazy expansion and the paper's ablation measure `end_to_end` too
    # (sweep.E2E_GUARDS), against the engine phase's `e2e` unit on their cell: the default
    # Layouts, the same metric, cost-based, once.
    e2e_arms = sorted({(k[2], k[4]) for k in med if k[0] == "end_to_end" and k[1] == tag
                       and k[3] == "cost-based" and k[4] not in ("default", "e2e") and not is_k_arm(k[4])})
    if e2e_arms:
        print(f"\n=== {tag}: end_to_end, arms (cost-based; arm / the `e2e` unit, geomean over shared queries)")
    for cell, arm in e2e_arms:
        sq = [k[5] for k in med if k[:5] == ("end_to_end", tag, cell, "cost-based", arm)
              and ("end_to_end", tag, cell, "cost-based", "e2e", k[5]) in med]
        if not sq:
            print(f"    {cell:7} {arm:11} no query shared with the `e2e` unit")
            continue
        r = [med[("end_to_end", tag, cell, "cost-based", arm, q)]
             / med[("end_to_end", tag, cell, "cost-based", "e2e", q)] for q in sq]
        n = min(reps[("end_to_end", tag, cell, "cost-based", arm, q)] for q in sq)
        print(f"    {cell:7} {arm:11} {gm(r):6.2f}x  (min {min(r):.2f}, max {max(r):.2f}; {len(sq)} q, {n}r)")
    # The paper's ablation (sweep.PAPER_ABLATION, in the shape of TUM-I2082's Table 6): each
    # step against the paper unit, per metric, over the queries both have.
    lines = []
    for metric in ("build", "iteration", "end_to_end", "space"):
        for arm, _, _ in PAPER_ABLATION:
            sq = [k[5] for k in med if k[:5] == (metric, tag, "hash", "cost-based", arm)
                  and (metric, tag, "hash", "cost-based", PAPER[0], k[5]) in med]
            if sq:
                r = [med[(metric, tag, "hash", "cost-based", arm, q)]
                     / med[(metric, tag, "hash", "cost-based", PAPER[0], q)] for q in sq]
                n = min(reps[(metric, tag, "hash", "cost-based", arm, q)] for q in sq)
                lines.append(f"    {metric:10} {arm:11} {gm(r):6.2f}x  (min {min(r):.2f}, max {max(r):.2f}; {len(sq)} q, {n}r)")
    if lines:
        print(f"\n=== {tag}: paper ablation (step / {PAPER[0]}, hash, cost-based; geomean over shared queries)")
        print("\n".join(lines))
    if (RUN / "queries.json").exists() and tag in (sets := json.loads((RUN / "queries.json").read_text())):
        ex = [(b.removeprefix("sw-"), q, why) for b, v in sets[tag]["benches"].items()
              for q, why in v["index"]["excluded"].items() if why != "not run"]
        if ex:
            print(f"  {INDEX} excluded, cost-based ({len(ex)} q; the shared cells ran them):" + listed(ex))
    # The external engines (the engine phase: cost-based, once), on like-for-like pairs only:
    # DuckDB's `end_to_end` against every kermit cell's (`e2e` units); Nemo's `build` and
    # `space` against the replicates' default units, its `materialize` against the `mat` units.
    kermit, lines = [*CELLS, INDEX], []
    for eng, metric, karm in (("duckdb", "end_to_end", "e2e"), ("nemo", "build", "default"),
                              ("nemo", "materialize", "mat"), ("nemo", "space", "default")):
        f = fb if metric == "space" else ft
        eq = sorted({k[5] for k in med if k[:5] == (metric, tag, eng, "cost-based", "default")})
        if not eq:
            continue
        lines.append(f"  {eng} {metric} ({len(eq)} q): gm {f(gm([med[(metric, tag, eng, 'cost-based', 'default', q)] for q in eq]))}")
        for c in kermit:
            qs = [q for q in eq if (metric, tag, c, "cost-based", karm, q) in med]
            if qs:
                r = [med[(metric, tag, eng, "cost-based", "default", q)] / med[(metric, tag, c, "cost-based", karm, q)]
                     for q in qs]
                lines.append(f"    {eng} / {c:7} {gm(r):7.2f}x  (min {min(r):.2f}, max {max(r):.2f}; {len(qs)} q)")
        if metric != "space":
            allq = [q for q in eq if all((metric, tag, c, "cost-based", karm, q) in med for c in kermit)]
            unit = lambda c, q: med[(metric, tag, c, "cost-based", "default" if c == eng else karm, q)]  # noqa: E731
            if allq:
                wins = collections.Counter(min([eng, *kermit], key=lambda c: unit(c, q)) for q in allq)
                lines.append(f"    fewest ns per query ({len(allq)} q all five ran): {dict(wins)}")
        if eng == "duckdb" and run_schema < duckdb_rerun.SCHEMA:
            lines.append("    CAVEAT (KERMI-18): before v9 DuckDB's timed build copies every index's rows and "
                         "prepares its statement, so DuckDB's times here are too high"
                         + ("; the DuckDB re-run's table below replaces them" if rerun else ""))
    if lines:
        print(f"\n=== {tag}: external engines, cost-based (engine phase; like-for-like pairs only)")
        print("\n".join(lines))
    # From v9 on (KERMI-19) the engine phase's DuckDB and `e2e` units also measure `planning`,
    # which neither side's `end_to_end` holds: DuckDB against each cell with each side's
    # planning added, in the DuckDB re-run's layout (duckdb_rerun.tables), from this run's own
    # steps. A v8 run has no `planning` medians, so it prints nothing here.
    own = {(metric, tag, cell, q): v for (metric, t, cell, opt, arm, q), v in med.items()
           if t == tag and metric in ("end_to_end", "planning") and opt == "cost-based"
           and arm == ("default" if cell == "duckdb" else "e2e")}
    if any(k[0] == "planning" and k[2] == "duckdb" for k in own) \
            and (pl := duckdb_rerun.tables(tag, {"med": own})):
        print(f"\n=== {tag}: DuckDB against each cell, without planning and with each side's added "
              f"(engine phase, report v{run_schema}; query in, answers out = end_to_end + planning)")
        print("\n".join(pl))
    if (RUN / "queries.json").exists() and tag in sets:
        for eng in ENGINES:
            ex = [(b.removeprefix("sw-"), q, why + ("; measured in the over-limit re-run below" if
                   over_limit_rows.get((b, q), {}).get(eng, {}).get("status") == "verified" else ""))
                  for b, v in sets[tag]["benches"].items()
                  for q, why in v["engines"][eng]["excluded"].items() if why != "not run"]
            if ex:
                print(f"  {eng} excluded, cost-based ({len(ex)} q; the shared cells ran them):" + listed(ex))
    ol = {k: v for k, v in over_limit_rows.items() if tag_of(k[0]) == tag}
    if ol:
        print(f"\n=== {tag}: over-limit re-run ({OL_RUN.name}): materialize at "
              f"{over_limit.OVER_LIMIT_BYTES / 2**30:.0f} GiB, one `bench probe` each (NOT Criterion), "
              "placement `preferred`")
        print("\n".join(over_limit.table(ol)))
    if rerun and (dr := duckdb_rerun.tables(tag, rerun, lambda metric, cell, q: med.get(  # noqa: B023
            (metric, tag, cell, "cost-based", "default" if cell == "duckdb" else "e2e", q)))):
        print(f"\n=== {tag}: DuckDB re-run ({DR_RUN.name}, report v{duckdb_rerun.SCHEMA}): no copy in DuckDB's "
              "build, no planning in any end_to_end; every unit ran the re-run's binary, once, cost-based")
        print("\n".join(dr))



def oxford_tables():
    """Scale and skew views of the Oxford workload. Keys are `ox-<dist>-s<n>/<query>`."""
    scales, dists, shapes = range(1, 7), ("uniform", "zipf"), ("binary-join", "triangle", "six-way")

    def at(metric, cell, opt, dist, n, shape):
        return med.get((metric, "ox", cell, opt, "default", f"ox-{dist}-s{n}/{shape}"))

    for metric in ("iteration", "build", "space"):
        f = fb if metric == "space" else ft
        for opt in OPTS:
            cells = [*CELLS, INDEX] if opt == "cost-based" else list(CELLS)
            if not any(at(metric, c, opt, d, n, s) for c in cells for d in dists for n in scales for s in shapes):
                continue
            print(f"\n=== ox: {metric} by scale, {opt} (median over replicates; - = side set or not run)")
            for cell in cells:
                for dist in dists:
                    for shape in shapes:
                        row = [at(metric, cell, opt, dist, n, shape) for n in scales]
                        print(f"  {cell:7} {dist:7} {shape:11}" + "".join(
                            f"  s{n} {f(v) if v is not None else '-':>10}" for n, v in zip(scales, row)))
            print(f"  zipf / uniform at matched scale (geomean over the scales both ran):")
            for cell in cells:
                parts = []
                for shape in shapes:
                    r = [z / u for n in scales
                         if (u := at(metric, cell, opt, "uniform", n, shape)) and (z := at(metric, cell, opt, "zipf", n, shape))]
                    parts.append(f"{shape} {gm(r):.2f}x ({len(r)})" if r else f"{shape} -")
                print(f"    {cell:7} " + ", ".join(parts))
            print(f"  column / tree (H4a: does skew widen ColumnTrie's lead?), geomean over scales:")
            for dist in dists:
                parts = []
                for shape in shapes:
                    r = [c / t for n in scales
                         if (t := at(metric, "tree", opt, dist, n, shape)) and (c := at(metric, "column", opt, dist, n, shape))]
                    parts.append(f"{shape} {gm(r):.2f}x ({len(r)})" if r else f"{shape} -")
                print(f"    {dist:7} " + ", ".join(parts))


if "ox" in tags:
    oxford_tables()


def rmat_tables():
    """Scale and skew views of the R-MAT grid (sweep.RMAT_GRID). Keys are
    `rmat-<skew>-s<n>/<query>`; a point outside the grid or in the side set shows `-`."""
    from sweep import RMAT_GRID
    skews = ("uniform", "mild", "graph500")
    scales = sorted({n for _, n in RMAT_GRID})
    queries = ("triangle", "path3", "cycle4", "clique4")

    def at(metric, cell, opt, skew, n, q):
        return med.get((metric, "rmat", cell, opt, "default", f"rmat-{skew}-s{n}/{q}"))

    for metric in ("iteration", "build", "space"):
        f = fb if metric == "space" else ft
        for opt in OPTS:
            cells = [*CELLS, INDEX] if opt == "cost-based" else list(CELLS)
            if not any(at(metric, c, opt, k, n, q) for c in cells for k in skews for n in scales for q in queries):
                continue
            print(f"\n=== rmat: {metric} by scale, {opt} (median over replicates; - = side set, not run or off the grid)")
            for cell in cells:
                for skew in skews:
                    for q in queries:
                        row = [at(metric, cell, opt, skew, n, q) for n in scales]
                        if any(v is not None for v in row):
                            print(f"  {cell:7} {skew:8} {q:8}" + "".join(
                                f"  s{n} {f(v) if v is not None else '-':>10}" for n, v in zip(scales, row)))
            print(f"  column / tree per skew, geomean over the scales both ran:")
            for skew in skews:
                parts = []
                for q in queries:
                    r = [c / t for n in scales
                         if (t := at(metric, "tree", opt, skew, n, q)) and (c := at(metric, "column", opt, skew, n, q))]
                    if r:
                        parts.append(f"{q} {gm(r):.2f}x ({len(r)})")
                print(f"    {skew:8} " + (", ".join(parts) or "-"))


if "rmat" in tags:
    rmat_tables()

def ksweep_table():
    """H5's queries-per-build clause (the K sweep, spec section 3): per swept query and pair
    (A builds faster, B iterates faster), K* from the prescreen's single runs, K* from the
    phases (the default units' build and iteration medians), the measured crossover K^ (where
    B's end_to_end / A's crosses 1) and K^ / K*(phases); then, per workload, the pairs where
    one cell won both phases on the Criterion queries (no crossover at any K)."""
    from ksweep import CELL_ORDER, crossings, crossover, k_star
    sel = json.loads((RUN / "ksweep.json").read_text())

    def m(metric, tag, cell, arm, q):
        return med.get((metric, tag, cell, "cost-based", arm, q))

    def fk(x):
        return "-" if x is None else f"{x:.3g}"

    print(f"\n=== K sweep: end_to_end with K queries per build, cost-based ({len(sel['entries'])} selected; "
          "A builds faster and B iterates faster in the prescreen)")
    print(f"  {'benchmark/query':34} {'A/B':15} {'K* pre':>7} {'K* phases':>9} {'K^':>7} {'K^/K*':>6}  B/A by K")
    for e in sel["entries"]:
        tag, q = e["tag"], f"{e['bench'].removeprefix('sw-')}/{e['query']}"
        for p in e["pairs"]:
            a, b = p["a"], p["b"]
            ph = [m(x, tag, c, "default", q) for c in (a, b) for x in ("build", "iteration")]
            kp = k_star(*ph) if None not in ph else None
            pts = [(k, m("end_to_end", tag, b, f"k{k}", q) / m("end_to_end", tag, a, f"k{k}", q))
                   for k in e["ks"] if m("end_to_end", tag, a, f"k{k}", q) and m("end_to_end", tag, b, f"k{k}", q)]
            kh, passes = crossover(pts), crossings(pts)
            # A and B come from the prescreen's single runs. The medians may disagree (K* from the
            # phases is then not positive); a ratio that rises through 1 at K^ is no H5
            # crossover; and a ratio that passes 1 more than once (noise) has no single K^. All
            # three are flagged, and none gives a K^/K* ratio.
            flipped = kp is not None and kp <= 0
            rising = kh is not None and (passes[0] > 0 if passes else pts[0][1] < pts[-1][1])
            multiple = len(passes) > 1
            ratio = (kh / kp if kh is not None and kp and not flipped and not rising and not multiple
                     else None)
            note = ((" [roles flipped in the medians]" if flipped else "")
                    + (" [the ratio rises through 1]" if rising else "")
                    + (f" [the ratio passes 1 {len(passes)} times; K^ is the first]" if multiple else ""))
            link = f" (linked from {e['linked_from'].removeprefix('sw-')})" if e["linked_from"] else ""
            print(f"  {q:34} {a + '/' + b:15} {fk(p['k_star']):>7} {fk(kp):>9} {fk(kh):>7} {fk(ratio):>6}  "
                  + " ".join(f"{k}:{r:.2f}" for k, r in pts) + link + note)
    print("  one cell won both phases (build and iteration medians, default layouts; of the queries where both cells have both):")
    for tag in tags:
        qs = sorted({k[5] for k in med if k[0] == "iteration" and k[1] == tag and k[3] == "cost-based" and k[4] == "default"})
        n, of = collections.Counter(), collections.Counter()
        for q in qs:
            have = [c for c in CELL_ORDER if m("build", tag, c, "default", q) and m("iteration", tag, c, "default", q)]
            for a in have:
                for b in have:
                    if a == b:
                        continue
                    of[(a, b)] += 1
                    if m("build", tag, a, "default", q) < m("build", tag, b, "default", q) \
                            and m("iteration", tag, a, "default", q) < m("iteration", tag, b, "default", q):
                        n[(a, b)] += 1
        if n:
            print(f"    {tag}: " + ", ".join(f"{a} over {b} on {c} of {of[(a, b)]}" for (a, b), c in sorted(n.items())))


def cardinality_table():
    """WatDiv under cardinality against cost-based (tier 2, spec section 1): `bench probe`
    single runs of the shared cells, the same binary, over the queries every cell verified
    under both. The structure ratios under each optimiser are the threat to validity of
    running one optimiser."""
    counts = collections.defaultdict(dict)  # (optimiser, cell) -> query -> count_s
    for f, opt in ((RUN / "prescreen/probe.jsonl", "cost-based"), (RUN / "prescreen/cardinality.jsonl", "cardinality")):
        if f.exists():
            for l in f.read_text().splitlines():
                r = json.loads(l)
                if ((r["label"], r["bench"], r["optimiser"], r["arm"]) == ("pre", "sw-wd-pre", opt, "default")
                        and r["status"] == "verified" and r["query"] != "calib" and r["cell"] in CELLS
                        and r["count_s"]):
                    counts[(opt, r["cell"])][r["query"]] = r["count_s"]
    if len(counts) != 2 * len(CELLS):
        return
    qs = sorted(set.intersection(*(set(v) for v in counts.values())))
    if not qs:
        return
    print(f"\n=== wd: cardinality against cost-based, count time, single runs ({len(qs)} q; NOT Criterion)")
    for c in CELLS:
        r = [counts[("cardinality", c)][q] / counts[("cost-based", c)][q] for q in qs]
        print(f"    {c:7} cardinality / cost-based {gm(r):6.2f}x  ({sum(x < 0.5 for x in r)} q over 2x faster under cardinality)")
    for opt in ("cost-based", "cardinality"):
        print(f"    {opt:12} " + ", ".join(
            f"{c}/tree {gm([counts[(opt, c)][q] / counts[(opt, 'tree')][q] for q in qs]):.2f}" for c in CELLS if c != "tree"))


# The thread curve's build modes (make_plan.py threads): (cell, arm prefix, label), each
# measured at sweep.THREADS against the serial unit whose contents and capacities it must
# reproduce: the default build, or for presized:N the serial build at root-capacity=tuples.
THREAD_MODES = (("tree", "p", "default", "TreeTrie parallel:N"),
                ("hash", "p", "default", "HashTrie parallel:N"),
                ("hash", "ps", "rt", "HashTrie presized:N"))


def threads_table():
    """The thread curve (KERMI-7): H2O 1e8 q5's build per build mode against N, from the
    stage's own steps (plan-threads.tsv, which sweep.PLAN_PARTS leaves out of every other
    table), read as the timed steps are: a finished step's report, its Criterion `build`
    median and its exact `space`. One replicate, under the placement pin.sh gives N (N <= 4
    one socket, 8 every physical core with interleaved memory, 16 every logical CPU)."""
    rows = [l.rstrip("\n").split("\t") for l in (RUN / "plan-threads.tsv").open() if l.strip()]
    unit, done = {}, 0  # (cell, arm) -> (build ns or None, space bytes or None)
    for sid, _, bench, query, cell, _, _, _, arm, _, _ in rows:
        log, rp = RUN / "logs/steps" / f"{sid}.log", RUN / "reports" / f"{sid}.json"
        if not (log.exists() and rp.exists()
                and log.read_text().rstrip().splitlines()[-1].startswith("END rc=0")):
            continue
        done += 1
        for r in json.loads(rp.read_text()):
            unit[(cell, arm)] = (
                next((crit.get((g["group"], g["function"])) for g in r["criterion_groups"]
                      if g["function"] == "build"), None),
                next((e["value"] for e in r["values"] if e["metric"] == "space"), None))
    if not rows:
        return
    print(f"\n=== threads: {base_bench(rows[0][2]).removeprefix('sw-')} {rows[0][3]}, build against N (thread curve, "
          f"plan-threads.tsv: {done} of {len(rows)} steps; one replicate, Criterion median; "
          "N <= 4 on one socket, 8 on every core, 16 on every logical CPU)")
    print(f"  {'build mode':22} {'serial':>9}" + "".join(f"{'N = ' + str(n):>18}" for n in THREADS))
    spaces = []
    for cell, prefix, base_arm, label in THREAD_MODES:
        base_build, base_space = unit.get((cell, base_arm), (None, None))
        line = f"  {label:22} {ft(base_build) if base_build else '-':>9}"
        differ = []
        for n in THREADS:
            b, sp = unit.get((cell, f"{prefix}{n}"), (None, None))
            line += f"{(ft(b) + (f' {b / base_build:5.2f}x' if base_build else '')) if b else '-':>18}"
            if sp is not None and base_space is not None and sp != base_space:
                differ.append(f"N = {n} {sp / 2**30:.2f} GiB")
        print(line)
        if base_space is not None:
            spaces.append(f"{label} {base_space / 2**30:.2f} GiB" + (
                f", but {', '.join(differ)}" if differ else ", the same at every N"))
    print("  serial: the default build, or for presized:N the serial build at root-capacity=tuples "
          "(`rt`); ratio = N threads / serial")
    if spaces:
        print("  space: " + "; ".join(spaces))


if (RUN / "ksweep.json").exists():
    ksweep_table()
if "wd" in tags:
    cardinality_table()
if "h2o" in tags and (RUN / "plan-threads.tsv").exists():
    threads_table()

side = RUN / "side/probe.jsonl"
if side.exists():
    latest = {}
    for l in side.read_text().splitlines():
        r = json.loads(l)
        rep, att = r["label"].removeprefix("side-r").split("-a")
        # The arm tells the engine phase's `mat` probes (with --materialize) from the
        # replicates' default ones on the same benchmark, cell and replicate.
        k = (r["bench"], r["query"], r["cell"], r["optimiser"], r["arm"], int(rep))
        if r["query"] != "calib" and (k not in latest or int(att) > latest[k][0]):
            latest[k] = (int(att), r)
    by = collections.defaultdict(list)
    nan = float("nan")
    for (b, q, c, o, a, rep), (_, r) in latest.items():
        ok = r["status"] == "verified"
        by[(b, q, c, o, a)].append(tuple((r.get(f) if ok and r.get(f) is not None else nan)
                                         for f in ("build_s", "count_s", "materialize_s")))
    print("\n=== side set: `bench probe` single runs, seconds (median over replicates; NOT Criterion)")
    print(f"  {'bench':22} {'query':10} {'cell':7} {'optimiser':12} {'arm':8} {'build':>9}   {'count':>9}"
          f"   {'materialize':>11}")
    for (b, q, c, o, a), v in sorted(by.items()):
        build, count, mat = (statistics.median(x) for x in zip(*v))
        print(f"  {b:22} {q:10} {c:7} {o:12} {a:8} {build:9.2f} s {count:9.2f} s {mat:11.2f} s  ({len(v)}r)")

if rerun and (lines := duckdb_rerun.side_table(rerun)):
    print(f"\n=== DuckDB re-run ({DR_RUN.name}): side set, `bench probe` single runs (NOT Criterion), "
          "the re-run's binary")
    print(f"  {'bench':22} {'query':10} {'cell':7} {'build':>9}   {'count':>9}   {'planning':>9}")
    print("\n".join(lines))
