"""make_plan.py's estimates over prescreen rows that hold no times."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sweep import CALIB, CELLS, QUERY_TIMEOUT_S, watchdog_s  # noqa: E402

SCRIPTS = Path(__file__).resolve().parents[1]
CALIB_S, DESCRIBE_S = 5.0, 25.0


def run(script, run_dir, *args):
    return subprocess.run([sys.executable, "-I", str(SCRIPTS / script), *args],
                          env={**os.environ, "SWEEP_RUN": str(run_dir)}, capture_output=True, text=True)


def row(cell, arm, query, **more):
    return {"label": "pre", "bench": "sw-wd-pre", "cell": cell, "optimiser": "cost-based",
            "arm": arm, "query": query, "status": "verified", **more}


def test_a_side_query_whose_materialize_guard_timed_out_costs_its_watchdog(tmp_path):
    """Arm guards are judged over the Criterion set (select_queries.py), but a `mat` side step
    runs every side-set query. A query whose count verifies and whose `materialize` guard
    timed out therefore reaches the estimate as a row without times (the dry run of the thesis
    plan over the pilot's rows, 2026-12-11: `KeyError: 'build_s'`, and no plan). The step runs
    that query to its watchdog again, so the watchdog is its cost."""
    times = {"build_s": 1.0, "count_s": 20.0, "interval_s": DESCRIBE_S}  # over CRIT_MAX_S: side
    rows = []
    for cell in CELLS:
        rows.append(row(cell, "default", CALIB, interval_s=CALIB_S))
        rows.append(row(cell, "default", "q1", **times))
        rows.append(row(cell, "materialize", "q1", materialize_s=30.0, **times))
    timed_out = {**row("hash", "materialize", "q1"), "status": "timeout"}  # as probe.py writes it
    rows = [timed_out if (r["cell"], r["arm"]) == ("hash", "materialize") else r for r in rows]
    (tmp_path / "prescreen").mkdir()
    (tmp_path / "prescreen/probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    s = run("select_queries.py", tmp_path, "--tier", "1")
    assert s.returncode == 0, s.stdout + s.stderr
    sets = json.loads((tmp_path / "queries.json").read_text())["wd"]
    assert sets["benches"]["sw-wd"]["by_opt"]["cost-based"]["side"] == ["q1"]

    p = run("make_plan.py", tmp_path, "--part", "t1")
    assert p.returncode == 0, p.stdout + p.stderr
    mat = {f[4]: float(f[-1]) for f in (line.split("\t") for line in p.stdout.splitlines())
           if f[1] == "side-engines" and f[8] == "mat"}
    assert watchdog_s("sw-wd") == QUERY_TIMEOUT_S
    assert mat == {"tree": round(1.1 * (CALIB_S + DESCRIBE_S) / 60 + 0.05, 2),
                   "column": round(1.1 * (CALIB_S + DESCRIBE_S) / 60 + 0.05, 2),
                   "hash": round(1.1 * (CALIB_S + QUERY_TIMEOUT_S) / 60 + 0.05, 2)}


def test_the_engine_phase_measures_planning_beside_end_to_end(tmp_path):
    """From report v9 (KERMI-19) DuckDB's step and every kermit cell's `e2e` unit measure
    `end-to-end planning`, so analyse.py can add each side's planning; Nemo's and the `mat`
    units' metrics are unchanged. Each step's estimate holds one `planning` function per
    query (sweep.query_seconds)."""
    from sweep import ENGINES, KERMIT_ENGINE_UNITS, query_seconds
    assert ENGINES == {"duckdb": "end-to-end planning", "nemo": "build materialize space"}
    assert KERMIT_ENGINE_UNITS == {"e2e": "end-to-end planning", "mat": "materialize"}
    times = {"build_s": 0.5, "count_s": 0.2, "interval_s": 2.0}
    rows = [row(cell, "default", q, **({"interval_s": CALIB_S} if q == CALIB else times))
            for cell in (*CELLS, "index", "duckdb") for q in (CALIB, "q1")]
    (tmp_path / "prescreen").mkdir()
    (tmp_path / "prescreen/probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    steps = []
    for tier, part in ((1, "t1"), (2, "t2")):
        s = run("select_queries.py", tmp_path, "--tier", str(tier))
        assert s.returncode == 0, s.stdout + s.stderr
        p = run("make_plan.py", tmp_path, "--part", part)
        assert p.returncode == 0, p.stdout + p.stderr
        steps += [line.split("\t") for line in p.stdout.splitlines()]
    engines = {(f[4], f[8]): f for f in steps if f[1] == "engines"}
    assert {k: f[6] for k, f in engines.items() if k[1] != "mat"} == {
        ("tree", "e2e"): "end-to-end planning", ("column", "e2e"): "end-to-end planning",
        ("hash", "e2e"): "end-to-end planning", ("index", "e2e"): "end-to-end planning",
        ("duckdb", "default"): "end-to-end planning"}
    # n = 20: the plan's run dir has no PILOT marker (this process's sweep.SAMPLES may be the
    # pilot's 10, read from the harness's own dir).
    est = round(1.1 * (CALIB_S + query_seconds(times, "end-to-end planning", n=20)) / 60 + 0.05, 2)
    assert float(engines[("tree", "e2e")][-1]) == est
    assert est > round(1.1 * (CALIB_S + query_seconds(times, "end-to-end", n=20)) / 60 + 0.05, 2)
