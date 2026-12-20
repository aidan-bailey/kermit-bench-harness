"""analyse.py on a tiny run of the engine phase (KERMI-19): from report v9 on, DuckDB against
each cell without planning and with each side's added, from the run's own steps."""

import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
# cell -> (end_to_end, planning), ns: DuckDB 2 + 2 ms; without planning the index cell is the
# fastest of the five, with it the column cell is.
NS = {"tree": (4e6, 1e6), "column": (2e6, 1e6), "hash": (8e6, 1e6), "index": (1e6, 3e6),
      "duckdb": (2e6, 2e6)}


def fake_run(run: Path, schema: int) -> None:
    """WatDiv's engine phase, one query: the four kermit cells' `e2e` units and DuckDB's step,
    each with its log, report and Criterion estimates. A v8 run measures no `planning`."""
    metrics = "end-to-end planning" if schema >= 9 else "end-to-end"
    fns = ("end_to_end", "planning") if schema >= 9 else ("end_to_end",)
    plan = []
    for i, cell in enumerate(NS, 1):
        sid = f"t1_{i:04d}-wd-cb-{cell}-r1"
        bench = f"sw-wd-cb-{cell}" if cell in ("index", "duckdb") else "sw-wd-cb"
        arm = "default" if cell == "duckdb" else "e2e"
        plan.append("\t".join(map(str, (sid, "engines", bench, "-", cell, "cost-based", metrics, 1,
                                        arm, "-", 1.0))))
        (run / "logs/steps").mkdir(parents=True, exist_ok=True)
        (run / "logs/steps" / f"{sid}.log").write_text("START\nEND rc=0\n")
        group, groups = f"s{sid.split('-')[0]}/q1", []
        for fn, v in zip(fns, NS[cell]):
            d = run / "criterion" / f"{sid.split('-')[0]}_q1" / fn / "new"
            d.mkdir(parents=True)
            (d / "benchmark.json").write_text(json.dumps({"group_id": group, "function_id": fn}))
            (d / "estimates.json").write_text(json.dumps({"median": {"point_estimate": v}}))
            groups.append({"group": group, "function": fn})
        (run / "reports").mkdir(exist_ok=True)
        (run / "reports" / f"{sid}.json").write_text(json.dumps([{
            "schema_version": schema, "axes": {"query": "q1", "plan": "P"},
            "criterion_groups": groups, "values": []}]))
    (run / "plan-t1.tsv").write_text("".join(r + "\n" for r in plan))


def analyse(run: Path) -> str:
    env = {**os.environ, "SWEEP_RUN": str(run), "OVERLIMIT_RUN": str(run / "none"),
           "DUCKDB_RUN": str(run / "none")}
    return subprocess.run([sys.executable, "-I", str(SCRIPTS / "analyse.py"), "--tag", "wd"],
                          env=env, check=True, capture_output=True, text=True).stdout


def test_a_v9_run_compares_duckdb_with_each_cell_with_and_without_planning(tmp_path):
    fake_run(tmp_path, 9)
    out = analyse(tmp_path)
    assert "schema: 5 reports and probe rows, 0 not at v9" in out
    assert "CAVEAT (KERMI-18)" not in out
    head = "=== wd: DuckDB against each cell, without planning and with each side's added"
    assert head in out
    table = out.split(head, 1)[1].splitlines()[1:]
    assert table[0] == "  duckdb end_to_end (1 q): gm 2.00 ms"
    assert table[1].split() == ("duckdb / tree 0.50x (min 0.50, max 0.50; 1 q) with planning "
                                "0.80x (min 0.80, max 0.80; 1 q)").split()
    assert table[4].split()[:4] == ["duckdb", "/", "index", "2.00x"] and "1.00x" in table[4]
    assert table[5] == "    fewest ns per query (1 q all five ran): {'index': 1}"
    assert table[6] == "    fewest ns per query with planning (1 q all five ran): {'column': 1}"
    assert table[7].startswith("  planning, gm: tree ") \
        and table[7].endswith("index 3.00 ms (1 q), duckdb 2.00 ms (1 q)")
    assert not any("re-run / sweep" in line for line in table)  # no other run to compare with


def test_a_v8_run_keeps_its_caveat_and_has_no_planning_table(tmp_path):
    """The first thesis sweep ran at v8: it is checked against v8, not sweep.SCHEMA, and its
    DuckDB times carry the KERMI-18 caveat."""
    fake_run(tmp_path, 8)
    out = analyse(tmp_path)
    assert "schema: 5 reports and probe rows, 0 not at v8" in out
    assert "CAVEAT (KERMI-18)" in out
    assert "DuckDB against each cell" not in out
