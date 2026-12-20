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


# (cell, arm) -> (build s, space bytes) of a tiny thread curve: N = 1 and 16 only, and
# presized:16 with a different space, which the table must point out.
THREAD_UNITS = {("tree", "default"): (30.0, 8 << 30), ("tree", "p1"): (33.0, 8 << 30),
                ("tree", "p16"): (12.0, 8 << 30), ("hash", "default"): (60.0, 14 << 30),
                ("hash", "p1"): (150.0, 14 << 30), ("hash", "rt"): (40.0, 14 << 30),
                ("hash", "ps1"): (38.0, 14 << 30), ("hash", "ps16"): (10.0, 15 << 30)}


def fake_threads(run: Path) -> None:
    """plan-threads.tsv with its steps' logs, reports and Criterion `build` estimates, and an
    empty tier-1 plan (analyse.py reads the tiers' plans first). One more step is planned but
    never finished, so it counts as not done and its unit shows `-`."""
    (run / "plan-t1.tsv").write_text("")
    plan = []
    units = [*THREAD_UNITS.items(), (("hash", "p16"), (None, None))]
    for i, ((cell, arm), (build_s, space)) in enumerate(units, 1):
        sid = f"t{i:03d}-h2o8-cb-{cell}-{arm}-r1"
        plan.append("\t".join(map(str, (sid, "threads", "sw-h2o-1e8-pre", "q5", cell, "cost-based",
                                        "build space", 1, arm, "-", 1.0))))
        if build_s is None:
            continue
        (run / "logs/steps").mkdir(parents=True, exist_ok=True)
        (run / "logs/steps" / f"{sid}.log").write_text("START\nEND rc=0\n")
        group = f"s{sid.split('-')[0]}/sw-h2o-1e8-pre/q5"
        d = run / "criterion" / sid.split("-")[0] / "build" / "new"
        d.mkdir(parents=True)
        (d / "benchmark.json").write_text(json.dumps({"group_id": group, "function_id": "build"}))
        (d / "estimates.json").write_text(json.dumps({"median": {"point_estimate": build_s * 1e9}}))
        (run / "reports").mkdir(exist_ok=True)
        (run / "reports" / f"{sid}.json").write_text(json.dumps([{
            "schema_version": 9, "axes": {"query": "q5", "plan": "K"},
            "criterion_groups": [{"group": group, "function": "build", "metric": "time"}],
            "values": [{"metric": "space", "value": space}]}]))
    (run / "plan-threads.tsv").write_text("".join(r + "\n" for r in plan))


def test_the_thread_curve_is_a_table_per_build_mode(tmp_path):
    """KERMI-7: the threads stage's build against N per build mode, each against its serial
    unit (`rt` for presized:N), with the space checked across N."""
    fake_threads(tmp_path)
    env = {**os.environ, "SWEEP_RUN": str(tmp_path), "OVERLIMIT_RUN": str(tmp_path / "none"),
           "DUCKDB_RUN": str(tmp_path / "none")}
    out = subprocess.run([sys.executable, "-I", str(SCRIPTS / "analyse.py"), "--tag", "h2o"],
                         env=env, check=True, capture_output=True, text=True).stdout
    head = "=== threads: h2o-1e8 q5, build against N (thread curve, plan-threads.tsv: 8 of 9 steps"
    assert head in out
    table = out.split(head, 1)[1].splitlines()[1:]
    assert table[0].split()[:4] == ["build", "mode", "serial", "N"]
    assert table[1].split() == ["TreeTrie", "parallel:N", "30.00", "s", "33.00", "s", "1.10x",
                                "-", "-", "-", "12.00", "s", "0.40x"]
    assert table[2].split() == ["HashTrie", "parallel:N", "60.00", "s", "150.00", "s", "2.50x",
                                "-", "-", "-", "-"]  # p16 planned, not finished
    assert table[3].split() == ["HashTrie", "presized:N", "40.00", "s", "38.00", "s", "0.95x",
                                "-", "-", "-", "10.00", "s", "0.25x"]
    assert table[5] == ("  space: TreeTrie parallel:N 8.00 GiB, the same at every N; HashTrie parallel:N "
                        "14.00 GiB, the same at every N; HashTrie presized:N 14.00 GiB, but N = 16 15.00 GiB")
    assert "=== threads" not in subprocess.run(
        [sys.executable, "-I", str(SCRIPTS / "analyse.py"), "--tag", "wd"],
        env=env, check=True, capture_output=True, text=True).stdout  # H2O's alone
