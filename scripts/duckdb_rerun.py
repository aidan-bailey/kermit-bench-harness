"""The DuckDB re-run (KERMI-18, the user, 2026-12-20): everything the thesis sweep compared
with DuckDB, measured again with one later binary, in a run dir of its own so the sweep's
dataset keeps one binary and one report schema (README, "The DuckDB re-run").

The sweep's binary (kermit 385a47d1, report v8) charged DuckDB two costs no kermit cell pays:
its timed `build` copied every index's rows into a temporary table, which DuckDB does not
need, and prepared the statement, which is planning, while a kermit cell's planning is
untimed. kermit 3576fcb8 (report v9) removes the copy, prepares DuckDB's statement in the
untimed load, and adds `planning` as a metric of its own on DuckDB and on the kermit cells,
so a query-in, answer-out time is `end_to_end + planning` on either side.

The re-run's plan is drawn from the sweep's own plan files, so every step runs the set the
sweep ran (the sets were chosen from the sweep's prescreen and stay as they are):
- `engines`: on every benchmark DuckDB ran, DuckDB's Criterion step and the four kermit
  cells' `e2e` units, each measuring `end-to-end planning`. The kermit cells run again
  because the binary differs (the user, 2026-12-20, option 2): it also carries the Leapfrog
  Triejoin changes of kermit ac16897b, so the sweep's `e2e` units are not its pair. The units
  of a benchmark run together, rotated per benchmark as make_plan.py's engine phase rotates
  them; in the sweep, DuckDB ran a tier after the tier-1 workloads' `e2e` units.
- `side-engines`: the side sets' single runs (`bench probe`, which records a single-run
  `planning` from v9 on), DuckDB's and the kermit cells' default ones on the same benchmarks.
The scale probes (duckdb_rerun.sh) follow the plan. Nemo, the `mat` units, the arms and the
replicates are not re-run: nothing in them is compared with DuckDB.

Estimates are the sweep's, from its prescreen, plus `planning`'s Criterion function per query
(sweep.query_seconds). DuckDB's are then mostly too high, since its steps lose the copy.

analyse.py reads the outcome through `load`, `tables` and `side_table`: a table per workload
beside the sweep's own, and the re-run's side rows. Nothing of it joins a median of the sweep.
PyYAML is imported only where staging needs it, since analyse.py runs on a python3 without it.

    python3 -I duckdb_rerun.py plan <thesis run dir> > plan-duckdb.tsv   # stderr: the estimate
    python3 -I duckdb_rerun.py stage <thesis run dir>   # the plan's and the scale benchmarks
"""

from __future__ import annotations

import collections
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sweep import (CELLS, INDEX, PLAN_PARTS, RUN, SCALE, base_bench, query_seconds,  # noqa: E402
                   tag_of)

PLAN = "plan-duckdb.tsv"
PART = "d"  # step ids `d_0001-...`: run_bench.sh names a step's Criterion group `sd_0001`
# The report schema of the re-run's binary: v9 changed what DuckDB's time metrics measure and
# added `planning` (kermit docs/specs/bench-report-schema.md).
SCHEMA = 9
KERMIT = (*CELLS, INDEX)
UNIT_ORDER = (*KERMIT, "duckdb")
# The plan's columns (make_plan.py).
ID, PHASE, BENCH, QUERY, CELL, OPT, METRICS, REP, ARM, FLAGS, EST = range(11)
# `planning` per query: the describe step is in the step's estimate already.
PLANNING_S = (query_seconds({"build_s": 0.0, "count_s": 0.0, "interval_s": 0.0}, "planning")
              - query_seconds({"build_s": 0.0, "count_s": 0.0, "interval_s": 0.0}, ""))


def rotated(units, r, step=3):
    """make_plan.py's rotation: the unit order moves on and alternates direction per
    benchmark, so drift never favours DuckDB or a kermit cell."""
    k = (r - 1) * step % len(units)
    out = units[k:] + units[:k]
    return out if r % 2 else out[::-1]


def sweep_rows(src: Path) -> list[list[str]]:
    """Every step of the sweep's plan parts, in run order."""
    rows = []
    for part in PLAN_PARTS:
        f = src / f"plan-{part}.tsv"
        rows += [l.split("\t") for l in f.read_text().splitlines() if l] if f.exists() else []
    return rows


def criterion_queries(sets: dict, bench: str, cell: str) -> int:
    """How many queries a Criterion step of `cell` on `bench` runs (queries.json)."""
    b = sets[tag_of(bench)]["benches"][base_bench(bench)]
    own = (b["index"] if cell == INDEX else b["engines"][cell] if cell == "duckdb"
           else b["by_opt"]["cost-based"])
    return len(own["criterion"])


def plan(src: Path) -> list[list[str]]:
    """The re-run's steps, from the sweep's plan files and query sets in `src`."""
    rows = sweep_rows(src)
    sets = json.loads((src / "queries.json").read_text())
    bases = {base_bench(r[BENCH]) for r in rows if r[CELL] == "duckdb"}

    def ours(r, phase, arm):  # a step of the sweep's that is DuckDB's, or a kermit cell's pair
        return base_bench(r[BENCH]) in bases and (
            (r[CELL] == "duckdb" and r[PHASE] in ("engines", "side-engines"))
            or (r[CELL] in KERMIT and r[PHASE] == phase and r[ARM] == arm))

    out = []
    for phase, picked in (
            ("engines", [r for r in rows if r[METRICS] != "side" and ours(r, "engines", "e2e")]),
            ("side-engines", [r for r in rows if r[METRICS] == "side" and ours(r, "side-r1", "default")])):
        by_base = collections.defaultdict(dict)  # in the order the sweep first ran each benchmark
        for r in picked:
            assert r[CELL] not in by_base[base_bench(r[BENCH])], f"two steps of one unit: {r[ID]}"
            by_base[base_bench(r[BENCH])][r[CELL]] = r
        for i, units in enumerate(by_base.values(), 1):
            for r in rotated([units[c] for c in UNIT_ORDER if c in units], i):
                est = float(r[EST])
                metrics = r[METRICS]
                # A v8 sweep's engine steps measured `end-to-end` alone; a v9 sweep's
                # (KERMI-19) measure `planning` too, and their estimates include it.
                if phase == "engines" and metrics != "end-to-end planning":
                    assert metrics == "end-to-end", r
                    metrics = "end-to-end planning"
                    est = round(est + 1.1 * criterion_queries(sets, r[BENCH], r[CELL]) * PLANNING_S / 60, 2)
                out.append([r[ID], phase, r[BENCH], r[QUERY], r[CELL], r[OPT], metrics, r[REP],
                            r[ARM], r[FLAGS], str(est)])
    for i, r in enumerate(out, 1):
        r[ID] = f"{PART}_{i:04d}-{r[ID].split('-', 1)[1]}"
    return out


def summary(steps: list[list[str]]) -> str:
    """The plan's estimate per phase and system, for the review a chain part gets from review.py."""
    est = collections.defaultdict(lambda: [0, 0.0])
    for r in steps:
        e = est[(r[PHASE], "duckdb" if r[CELL] == "duckdb" else "kermit cells")]
        e[0] += 1
        e[1] += float(r[EST])
    total = sum(m for _, m in est.values())
    return (f"{PLAN}: {len(steps)} steps, est. {total / 60:.1f} h ("
            + ", ".join(f"{p} {who} {n} steps {m / 60:.1f} h" for (p, who), (n, m) in est.items()) + ")")


def stage(src: Path) -> None:
    """Writes the plan's benchmarks and the scale candidates' `<name>-pre` into this run's
    cache, each with the sweep's own queries and relation list and hard links to the sweep's
    files (stage.py `write_bench`). A scale candidate the sweep did not stage is skipped."""
    import yaml
    from stage import write_bench
    cache = src / "cache/kermit/benchmarks"
    names = sorted({r[BENCH] for r in plan(src)})
    scale = [f"{name}-pre" for stages in SCALE.values() for name, _ in stages]
    for name in (*names, *(s for s in scale if (cache / s / "benchmark.yml").exists())):
        d = yaml.safe_load((cache / name / "benchmark.yml").read_text())
        write_bench(name, d["relations"], d["queries"], cache / name,
                    f"DuckDB re-run (KERMI-18) of {src.name}'s {name}: {d.get('description', '')}",
                    {"variant": "duckdb-rerun", "source": str(cache / name)})


def load(run: Path) -> dict:
    """The re-run's outcome in `run`:
    - `med`: (function, tag, cell, `<bench>/<query>`) -> Criterion's median in ns, from the
      finished steps (one replicate, so no median over replicates);
    - `side`: (bench, query, cell) -> the latest attempt's row of side/probe.jsonl;
    - `steps`: (finished, planned); `schemas`: schema_version -> reports and verified rows."""
    plan_file = run / PLAN
    steps = {f[ID]: f for f in (l.split("\t") for l in plan_file.read_text().splitlines() if l)} \
        if plan_file.exists() else {}
    crit = {}
    for bj in (run / "criterion").glob("*/*/new/benchmark.json"):
        b = json.loads(bj.read_text())
        est = json.loads((bj.parent / "estimates.json").read_text())
        crit[(b["group_id"], b["function_id"])] = est["median"]["point_estimate"]
    med, schemas, done = {}, collections.Counter(), 0
    for sid, f in steps.items():
        log = run / "logs/steps" / f"{sid}.log"
        if not log.exists() or not log.read_text().rstrip().splitlines()[-1].startswith("END rc=0"):
            continue
        done += 1
        rp = run / "reports" / f"{sid}.json"
        for r in json.loads(rp.read_text()) if rp.exists() else []:
            schemas[r.get("schema_version")] += 1
            q = f"{base_bench(f[BENCH]).removeprefix('sw-')}/{r['axes']['query']}"
            for g in r["criterion_groups"]:
                if (v := crit.get((g["group"], g["function"]))) is not None:
                    med[(g["function"], tag_of(f[BENCH]), f[CELL], q)] = v
    side, attempt = {}, {}
    probes = run / "side/probe.jsonl"
    for line in probes.read_text().splitlines() if probes.exists() else []:
        r = json.loads(line)
        k = (base_bench(r["bench"]), r["query"], r["cell"])
        att = int(r["label"].rsplit("-a", 1)[1])
        if r["query"] != "calib" and att > attempt.get(k, 0):
            attempt[k], side[k] = att, r
    for r in side.values():
        if r["status"] == "verified":
            schemas[r.get("schema_version")] += 1
    return {"med": med, "side": side, "steps": (done, len(steps)), "schemas": schemas}


def gm(xs):
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else float("nan")


def ft(ns):
    return f"{ns / 1e3:.1f} µs" if ns < 1e6 else f"{ns / 1e6:.2f} ms" if ns < 1e9 else f"{ns / 1e9:.2f} s"


def fx(r):
    """A ratio to two decimals, or to two significant digits below 0.1: without the copy
    DuckDB is hundreds of times faster than a kermit cell's build on some JOB queries."""
    return f"{r:.2f}" if r >= 0.095 else f"{r:.2g}"


def header(run: Path, res: dict) -> list[str]:
    """analyse.py's lines on the re-run as a whole: its steps and its schema check."""
    done, planned = res["steps"]
    off = {v: n for v, n in res["schemas"].items() if v != SCHEMA}
    return [f"DuckDB re-run ({run.name}): {done} of {planned} steps done; "
            f"{sum(res['schemas'].values())} reports and probe rows, {sum(off.values())} not at "
            f"v{SCHEMA}" + (f" {off}: NOT from the re-run's binary" if off else "")]


def tables(tag: str, res: dict, sweep_median=None) -> list[str]:
    """analyse.py's lines for one workload: DuckDB's `end_to_end` against each kermit cell's,
    all from the re-run, without planning and with each side's `planning` added; `planning`
    itself; and each unit against the sweep's own median (`sweep_median(metric, cell, q)`, None
    when the sweep has none): DuckDB's shows what the sweep's driver cost it, a kermit cell's
    what the other binary changed. Without `sweep_median` that last line is left out: a v9
    sweep's own engine phase (KERMI-19) passes its medians as `res["med"]` and has no other
    run to compare with."""
    if sweep_median is None:
        sweep_median = lambda metric, cell, q: None  # noqa: E731
    med = res["med"]

    def at(metric, cell, q):
        return med.get((metric, tag, cell, q))

    def total(cell, q):  # query in, answers out
        e, p = at("end_to_end", cell, q), at("planning", cell, q)
        return None if e is None or p is None else e + p

    eq = sorted(k[3] for k in med if k[:3] == ("end_to_end", tag, "duckdb"))
    if not eq:
        return []
    lines = [f"  duckdb end_to_end ({len(eq)} q): gm {ft(gm([at('end_to_end', 'duckdb', q) for q in eq]))}"]
    for c in KERMIT:
        qs = [q for q in eq if at("end_to_end", c, q) is not None]
        if not qs:
            continue
        r = [at("end_to_end", "duckdb", q) / at("end_to_end", c, q) for q in qs]
        line = f"    duckdb / {c:7} {fx(gm(r)):>7}x  (min {fx(min(r))}, max {fx(max(r))}; {len(qs)} q)"
        pq = [q for q in qs if total("duckdb", q) is not None and total(c, q) is not None]
        if pq:
            rp = [total("duckdb", q) / total(c, q) for q in pq]
            line += f"   with planning {fx(gm(rp)):>7}x  (min {fx(min(rp))}, max {fx(max(rp))}; {len(pq)} q)"
        lines.append(line)
    for label, value in (("", lambda c, q: at("end_to_end", c, q)), (" with planning", total)):
        allq = [q for q in eq if all(value(c, q) is not None for c in UNIT_ORDER)]
        if allq:
            wins = collections.Counter(min(UNIT_ORDER, key=lambda c: value(c, q)) for q in allq)
            lines.append(f"    fewest ns per query{label} ({len(allq)} q all five ran): {dict(wins)}")
    plans = [(c, [v for q in eq if (v := at("planning", c, q)) is not None]) for c in UNIT_ORDER]
    lines.append("  planning, gm: " + ", ".join(f"{c} {ft(gm(v))} ({len(v)} q)" for c, v in plans if v))
    against = []
    for c in UNIT_ORDER:
        r = [v / s for q in eq if (v := at("end_to_end", c, q)) is not None
             and (s := sweep_median("end_to_end", c, q)) is not None]
        if r:
            against.append(f"{c} {fx(gm(r))}x (min {fx(min(r))}, max {fx(max(r))}; {len(r)} q)")
    if against:
        lines.append("  end_to_end, re-run / sweep (DuckDB: without the sweep's copy and planning; a "
                     "kermit cell: the other binary): " + ", ".join(against))
    return lines


def side_table(res: dict) -> list[str]:
    """analyse.py's lines for the re-run's side rows: per (benchmark, query), each unit's one
    verified `bench probe`: build, count and planning."""
    by = collections.defaultdict(dict)
    for (bench, query, cell), r in res["side"].items():
        by[(bench, query)][cell] = r
    lines = []
    for (bench, query), cells in sorted(by.items()):
        for cell in UNIT_ORDER:
            r = cells.get(cell)
            if r is None:
                continue
            if r["status"] != "verified":
                lines.append(f"  {bench:22} {query:10} {cell:7} {r['status']}")
                continue
            p = r.get("planning_s")
            lines.append(f"  {bench:22} {query:10} {cell:7} {r['build_s']:9.2f} s {r['count_s']:9.2f} s "
                         + (f"{p * 1e3:9.2f} ms" if p is not None else f"{'-':>12}"))
    return lines


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "plan":
        steps = plan(Path(sys.argv[2]).resolve())
        for r in steps:
            print("\t".join(r))
        print(summary(steps), file=sys.stderr)
    elif mode == "stage":
        stage(Path(sys.argv[2]).resolve())
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
