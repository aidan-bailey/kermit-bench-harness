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
