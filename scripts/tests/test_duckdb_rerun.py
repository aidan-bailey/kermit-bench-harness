"""duckdb_rerun.py and duckdb_rerun.sh: the DuckDB re-run (KERMI-18, 2026-12-20)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml  # noqa: E402
from pytest import approx  # noqa: E402

SCRIPTS = Path(__file__).resolve().parents[1]


def step(sid, phase, bench, cell, metrics, arm="default", est=1.0, rep=1, flags="-"):
    return "\t".join(map(str, (sid, phase, bench, "-", cell, "cost-based", metrics, rep, arm, flags, est)))


def sets_of(n):
    """A benchmark's query sets as queries.json holds them, `n` Criterion queries everywhere."""
    own = {"criterion": [f"q{i}" for i in range(n)], "side": ["big"], "excluded": {}}
    return {"cells": ["tree", "column", "hash"], "dropped_cells": [], "by_opt": {"cost-based": own},
            "index": own, "engines": {"duckdb": own, "nemo": own}}


def fake_sweep(run: Path) -> None:
    """A sweep's plan parts: WatDiv (tier 1: its `e2e` units in t1, DuckDB in t2), LUBM
    (tier 2, DuckDB in t3) and LSQB (no engines), with the units the re-run leaves out."""
    run.mkdir(parents=True)
    t1 = [step("t1_0001-wd-cb-tree-r1", "r1", "sw-wd-cb", "tree", "build iteration space"),
          step("t1_0002-wds-cb-tree-r1", "side-r1", "sw-wd-cb-side", "tree", "side", est=2.0),
          step("t1_0003-wds-cb-index-r1", "side-r1", "sw-wd-cb-index-side", "index", "side", est=3.0),
          step("t1_0004-wd-cb-tree-e2e-r1", "engines", "sw-wd-cb", "tree", "end-to-end", "e2e", 10.0),
          step("t1_0005-wd-cb-tree-mat-r1", "engines", "sw-wd-cb", "tree", "materialize", "mat"),
          step("t1_0006-wd-cb-column-e2e-r1", "engines", "sw-wd-cb", "column", "end-to-end", "e2e"),
          step("t1_0007-wd-cb-hash-e2e-r1", "engines", "sw-wd-cb", "hash", "end-to-end", "e2e"),
          step("t1_0008-wd-cb-index-e2e-r1", "engines", "sw-wd-cb-index", "index", "end-to-end", "e2e"),
          step("t1_0009-wd-cb-nemo-r1", "engines", "sw-wd-cb-nemo", "nemo", "build materialize space"),
          step("t1_0010-wds-cb-tree-mat-r1", "side-engines", "sw-wd-cb-side", "tree", "side", "mat",
               flags="--materialize"),
          step("t1_0011-wd-cb-hash-k4-r1", "k-r1", "sw-wd-cb", "hash", "end-to-end", "k4",
               flags="--queries-per-build 4"),
          step("t1_0012-wd-cb-hash-pp16-r1", "r1", "sw-wd-cb", "hash", "build iteration space end-to-end", "pp16")]
    t2 = [step("t2_0001-wd-cb-tree-r2", "r2", "sw-wd-cb", "tree", "build iteration space", rep=2),
          step("t2_0002-wds-cb-tree-r2", "side-r2", "sw-wd-cb-side", "tree", "side", rep=2),
          step("t2_0003-lb-cb-tree-e2e-r1", "engines", "sw-lubm-cb", "tree", "end-to-end", "e2e"),
          step("t2_0004-lb-cb-column-e2e-r1", "engines", "sw-lubm-cb", "column", "end-to-end", "e2e"),
          step("t2_0005-wd-cb-duckdb-r1", "engines", "sw-wd-cb-duckdb", "duckdb", "end-to-end", est=7.0),
          step("t2_0006-wds-cb-duckdb-r1", "side-engines", "sw-wd-cb-duckdb-side", "duckdb", "side", est=4.0)]
    t3 = [step("t3_0001-lb-cb-duckdb-r1", "engines", "sw-lubm-cb-duckdb", "duckdb", "end-to-end"),
          step("t3_0002-l01-cb-tree-e2e-r1", "engines", "sw-lsqb-sf01-cb", "tree", "end-to-end", "e2e"),
          step("t3_0003-l01s-cb-tree-r1", "side-r1", "sw-lsqb-sf01-cb-side", "tree", "side")]
    for part, rows in (("t1", t1), ("t2", t2), ("t3", t3)):
        (run / f"plan-{part}.tsv").write_text("".join(r + "\n" for r in rows))
    (run / "queries.json").write_text(json.dumps({
        "wd": {"benches": {"sw-wd": sets_of(100)}}, "lubm": {"benches": {"sw-lubm": sets_of(10)}},
        "lsqb": {"benches": {"sw-lsqb-sf01": sets_of(4)}}}))


def test_the_plan_reruns_what_is_compared_with_duckdb_and_nothing_else(tmp_path):
    """DuckDB's own steps and, on the benchmarks DuckDB ran, the kermit cells' `e2e` units and
    their default side steps of replicate 1. Not Nemo, the `mat` units, the arms, the K sweep,
    the replicates, or LSQB, which ran no engine."""
    import duckdb_rerun
    fake_sweep(tmp_path / "t")
    steps = duckdb_rerun.plan(tmp_path / "t")
    f = duckdb_rerun
    assert [(r[f.PHASE], r[f.BENCH], r[f.CELL], r[f.ARM]) for r in steps] == [
        # WatDiv is the first benchmark: its units in order (the rotation starts at 0).
        ("engines", "sw-wd-cb", "tree", "e2e"), ("engines", "sw-wd-cb", "column", "e2e"),
        ("engines", "sw-wd-cb", "hash", "e2e"), ("engines", "sw-wd-cb-index", "index", "e2e"),
        ("engines", "sw-wd-cb-duckdb", "duckdb", "default"),
        # LUBM is the second: its three units reversed (rotated by three, which is a full
        # turn here), as make_plan.py's engine phase alternates direction per benchmark.
        ("engines", "sw-lubm-cb-duckdb", "duckdb", "default"), ("engines", "sw-lubm-cb", "column", "e2e"),
        ("engines", "sw-lubm-cb", "tree", "e2e"),
        ("side-engines", "sw-wd-cb-side", "tree", "default"),
        ("side-engines", "sw-wd-cb-index-side", "index", "default"),
        ("side-engines", "sw-wd-cb-duckdb-side", "duckdb", "default")]
    assert [r[f.ID] for r in steps][:2] == ["d_0001-wd-cb-tree-e2e-r1", "d_0002-wd-cb-column-e2e-r1"]
    assert len({r[f.ID].split("-")[0] for r in steps}) == len(steps)  # run_bench.sh's Criterion group
    assert all(r[f.FLAGS] == "-" and r[f.REP] == "1" and len(r) == 11 for r in steps)


def test_criterion_steps_measure_planning_too_and_cost_it(tmp_path):
    """Every Criterion step measures `end-to-end planning`; its estimate is the sweep's plus
    one `planning` function per query (planning takes milliseconds, so the function's floor).
    A side step is a `bench probe`, which records planning anyway, at the sweep's estimate."""
    import duckdb_rerun
    from sweep import FN_OVERHEAD
    fake_sweep(tmp_path / "t")
    f = duckdb_rerun
    steps = {(r[f.PHASE], r[f.CELL], r[f.BENCH]): r for r in f.plan(tmp_path / "t")}
    assert f.PLANNING_S == approx(1 + 1.2 + FN_OVERHEAD)
    tree = steps[("engines", "tree", "sw-wd-cb")]
    assert tree[f.METRICS] == "end-to-end planning"
    assert float(tree[f.EST]) == approx(round(10.0 + 1.1 * 100 * f.PLANNING_S / 60, 2))
    duck = steps[("engines", "duckdb", "sw-wd-cb-duckdb")]
    assert duck[f.METRICS] == "end-to-end planning"
    assert float(duck[f.EST]) == approx(round(7.0 + 1.1 * 100 * f.PLANNING_S / 60, 2))
    side = steps[("side-engines", "duckdb", "sw-wd-cb-duckdb-side")]
    assert (side[f.METRICS], float(side[f.EST])) == ("side", 4.0)
    assert "356" not in f.summary(list(steps.values())) and "11 steps" in f.summary(list(steps.values()))


def test_a_v9_sweeps_engine_steps_keep_their_planning_and_estimate(tmp_path):
    """A second sweep's plans (KERMI-19, report v9) already measure `end-to-end planning` in
    the engine phase, with planning in their estimates: the re-run plan keeps both as they are."""
    import duckdb_rerun
    fake_sweep(tmp_path / "t")
    f = duckdb_rerun
    for pf in (tmp_path / "t").glob("plan-*.tsv"):
        rows = [line.split("\t") for line in pf.read_text().splitlines()]
        for r in rows:
            if r[f.PHASE] == "engines" and r[f.METRICS] == "end-to-end":
                r[f.METRICS] = "end-to-end planning"
        pf.write_text("".join("\t".join(r) + "\n" for r in rows))
    steps = {(r[f.PHASE], r[f.CELL], r[f.BENCH]): r for r in f.plan(tmp_path / "t")}
    assert {r[f.METRICS] for (phase, _, _), r in steps.items() if phase == "engines"} == {"end-to-end planning"}
    assert float(steps[("engines", "tree", "sw-wd-cb")][f.EST]) == 10.0
    assert float(steps[("engines", "duckdb", "sw-wd-cb-duckdb")][f.EST]) == 7.0


def test_query_seconds_counts_a_planning_function():
    from sweep import FN_OVERHEAD, query_seconds
    rec = {"build_s": 1.0, "count_s": 0.5, "interval_s": 2.0}
    assert query_seconds(rec, "end-to-end planning", n=10) == approx(
        query_seconds(rec, "end-to-end", n=10) + 1 + 1.2 + FN_OVERHEAD)
    slow = {**rec, "planning_s": 2.0}  # a v9 probe row: planning measured
    assert query_seconds(slow, "planning", n=10) == approx(2.0 + 0.3 + 2.0 + 20.0 + FN_OVERHEAD)


def test_stage_links_the_plans_benchmarks_and_the_staged_scale_candidates(monkeypatch, tmp_path):
    import duckdb_rerun
    import stage
    src, out = tmp_path / "t", tmp_path / "d/cache/kermit/benchmarks"
    fake_sweep(src)
    cache = src / "cache/kermit/benchmarks"
    names = {r[duckdb_rerun.BENCH] for r in duckdb_rerun.plan(src)}
    for name in (*names, "sw-wd-cb-nemo", "sw-h2o-1e8-pre"):
        (cache / name).mkdir(parents=True)
        (cache / name / "edge.parquet").write_bytes(b"x")
        (cache / name / "benchmark.yml").write_text(yaml.safe_dump({
            "name": name, "description": "the sweep's",
            "relations": [{"name": "edge", "url": f"file://{cache / name}/edge.parquet"}],
            "queries": [{"name": "q1", "query": "Q(X) :- edge(X, Y).", "expected": 1}]}))
    monkeypatch.setattr(stage, "BENCH_DIR", out)
    duckdb_rerun.stage(src)
    assert sorted(p.name for p in out.iterdir()) == sorted([*names, "sw-h2o-1e8-pre"])  # no Nemo set
    for name in (*names, "sw-h2o-1e8-pre"):
        d = yaml.safe_load((out / name / "benchmark.yml").read_text())
        assert d["relations"] == [{"name": "edge", "url": f"file://{out / name}/edge.parquet"}]
        assert d["queries"] == [{"name": "q1", "query": "Q(X) :- edge(X, Y).", "expected": 1}]
        assert (out / name / "edge.parquet").stat().st_ino == (cache / name / "edge.parquet").stat().st_ino


def fake_rerun(run: Path, src: Path) -> None:
    """A re-run dir after its run: the plan, each step's log, its report and Criterion
    estimates (ns), and side rows with a contended first attempt."""
    import duckdb_rerun
    f = duckdb_rerun
    steps = f.plan(src)
    run.mkdir()
    (run / f.PLAN).write_text("".join("\t".join(r) + "\n" for r in steps))
    ns = {"tree": (4e6, 1e6), "column": (2e6, 1e6), "hash": (8e6, 1e6), "index": (1e6, 3e6),
          "duckdb": (2e6, 2e6)}  # cell -> (end_to_end, planning)
    for r in steps:
        if r[f.PHASE] != "engines":
            continue
        sid, cell = r[f.ID], r[f.CELL]
        (run / "logs/steps").mkdir(parents=True, exist_ok=True)
        # LUBM's column step failed: no report counts, whatever Criterion left behind.
        failed = (r[f.BENCH], cell) == ("sw-lubm-cb", "column")
        (run / "logs/steps" / f"{sid}.log").write_text("START\nEND rc=1\n" if failed else "START\nEND rc=0\n")
        group = f"s{sid.split('-')[0]}/q1"
        groups = []
        for fn, v in zip(("end_to_end", "planning"), ns[cell]):
            d = run / "criterion" / f"{sid.split('-')[0]}_q1" / fn / "new"
            d.mkdir(parents=True)
            (d / "benchmark.json").write_text(json.dumps({"group_id": group, "function_id": fn}))
            (d / "estimates.json").write_text(json.dumps({"median": {"point_estimate": v}}))
            groups.append({"group": group, "function": fn})
        (run / "reports").mkdir(exist_ok=True)
        (run / "reports" / f"{sid}.json").write_text(json.dumps([{
            "schema_version": 9, "axes": {"query": "q1"}, "criterion_groups": groups, "values": []}]))

    def probe(cell, label, build, **more):
        bench = f"sw-wd-cb{'-' + cell if cell in ('index', 'duckdb') else ''}-side"
        return {"label": label, "bench": bench, "cell": cell, "optimiser": "cost-based", "arm": "default",
                "query": "big", "status": "verified", "build_s": build, "count_s": 20.0,
                "planning_s": 0.0005, "schema_version": 9, **more}
    rows = [{**probe("tree", "side-r1-a1", 1.0), "query": "calib"}, probe("tree", "side-r1-a1", 99.0),
            probe("tree", "side-r1-a2", 3.0), probe("duckdb", "side-r1-a1", 0.0),
            {**probe("index", "side-r1-a1", 0.0), "status": "timeout"}]
    (run / "side").mkdir()
    (run / "side/probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


def test_load_reads_the_finished_steps_and_the_latest_side_attempt(tmp_path):
    import duckdb_rerun
    fake_sweep(tmp_path / "t")
    fake_rerun(tmp_path / "d", tmp_path / "t")
    res = duckdb_rerun.load(tmp_path / "d")
    assert res["steps"] == (7, 11)  # 8 Criterion steps, one of them failed; no side step log here
    assert res["med"][("end_to_end", "wd", "tree", "wd/q1")] == 4e6
    assert res["med"][("planning", "lubm", "duckdb", "lubm/q1")] == 2e6
    assert ("end_to_end", "lubm", "column", "lubm/q1") not in res["med"]
    assert sorted(res["side"]) == [("sw-wd", "big", "duckdb"), ("sw-wd", "big", "index"), ("sw-wd", "big", "tree")]
    assert res["side"][("sw-wd", "big", "tree")]["build_s"] == 3.0  # the second attempt, no calib
    assert res["schemas"] == {9: 7 + 2}  # the reports and the two verified side rows
    assert duckdb_rerun.header(tmp_path / "d", res) == [
        "DuckDB re-run (d): 7 of 11 steps done; 9 reports and probe rows, 0 not at v9"]
    empty = duckdb_rerun.load(tmp_path / "missing")
    assert (empty["med"], empty["side"], empty["steps"]) == ({}, {}, (0, 0))


def test_tables_compare_duckdb_with_each_cell_without_planning_and_with_it(tmp_path):
    """DuckDB 2 ms + 2 ms planning; tree 4 + 1, column 2 + 1, hash 8 + 1, index 1 + 3: without
    planning the index cell is fastest, with it column is."""
    import duckdb_rerun
    fake_sweep(tmp_path / "t")
    fake_rerun(tmp_path / "d", tmp_path / "t")
    res = duckdb_rerun.load(tmp_path / "d")
    sweep = {("end_to_end", "duckdb", "wd/q1"): 8e6, ("end_to_end", "tree", "wd/q1"): 5e6}
    lines = duckdb_rerun.tables("wd", res, lambda m, c, q: sweep.get((m, c, q)))
    assert lines[0] == "  duckdb end_to_end (1 q): gm 2.00 ms"
    assert lines[1].split() == ("duckdb / tree 0.50x (min 0.50, max 0.50; 1 q) with planning "
                                "0.80x (min 0.80, max 0.80; 1 q)").split()
    assert lines[4].split()[:4] == ["duckdb", "/", "index", "2.00x"] and "1.00x" in lines[4]
    assert lines[5] == "    fewest ns per query (1 q all five ran): {'index': 1}"
    assert lines[6] == "    fewest ns per query with planning (1 q all five ran): {'column': 1}"
    assert lines[7].startswith("  planning, gm: tree ") and lines[7].endswith("index 3.00 ms (1 q), duckdb 2.00 ms (1 q)")
    assert "tree 0.80x" in lines[8] and "duckdb 0.25x" in lines[8] and "column" not in lines[8]
    # LUBM: the column step failed, so there is no column line and no query all five ran.
    lubm = duckdb_rerun.tables("lubm", res, lambda m, c, q: None)
    assert [l.split()[:3] for l in lubm[1:2]] == [["duckdb", "/", "tree"]]
    assert not any("fewest" in l or "re-run / sweep" in l or "column" in l.split("planning, gm")[0] for l in lubm)
    assert duckdb_rerun.tables("job", res, lambda m, c, q: None) == []


def test_a_small_ratio_keeps_two_significant_digits():
    import duckdb_rerun
    assert [duckdb_rerun.fx(r) for r in (12.345, 0.5, 0.1, 0.0234, 0.00456)] == [
        "12.35", "0.50", "0.10", "0.023", "0.0046"]


def test_side_table_lists_each_unit_with_its_planning(tmp_path):
    import duckdb_rerun
    fake_sweep(tmp_path / "t")
    fake_rerun(tmp_path / "d", tmp_path / "t")
    lines = duckdb_rerun.side_table(duckdb_rerun.load(tmp_path / "d"))
    assert [l.split()[:3] for l in lines] == [["sw-wd", "big", c] for c in ("tree", "index", "duckdb")]
    assert lines[0].split()[3:] == ["3.00", "s", "20.00", "s", "0.50", "ms"]
    assert lines[1].split()[3:] == ["timeout"]


def test_probe_records_the_single_run_planning(tmp_path):
    """From report v9 `bench probe` holds a single-run `planning` value; an older report, and
    Nemo's, hold none."""
    import probe

    def report(values):
        return [{"schema_version": 9, "axes": {"query": "q1", "verified": True, "answer_rows": 3, "plan": "X"},
                 "metadata": [], "values": [{"function": fn, "estimator": est, "value": v}
                                            for fn, est, v in values]}]
    p = tmp_path / "report.json"
    p.write_text(json.dumps(report([("build", "single", 2e9), ("iteration", "single", 1e9),
                                    ("planning", "single", 450_000), ("space", "exact", 64)])))
    assert probe.report_values(p)["q1"]["planning_s"] == approx(0.00045)
    p.write_text(json.dumps(report([("build", "single", 2e9), ("iteration", "single", 1e9)])))
    assert probe.report_values(p)["q1"]["planning_s"] is None


def test_the_script_runs_the_plan_then_the_scale_probes_and_ends_like_the_chain():
    sh = (SCRIPTS / "duckdb_rerun.sh").read_text()
    run, scale = sh.index("PLAN=$PLAN scripts/run_bench.sh"), sh.index("scripts/scale_probe.sh \"$bench\"")
    assert run < scale < sh.index("$PY scripts/check_scale.py") < sh.rindex("CHAIN_EXIT=0")  # the sampler stops on it
    assert "PLAN=$PLAN scripts/run_bench.sh" in sh and "PLAN=plan-duckdb.tsv" in sh
    assert "no DEADLINE" in sh and 'fits "$est"' in sh
    assert "< /dev/null" in sh.split("scale_probe.sh \"$bench\"")[1].splitlines()[0]
    probe = (SCRIPTS / "scale_probe.sh").read_text()
    assert "for c in ${SCALE_CELLS-tree column hash index}; do" in probe


def test_imports_without_pyyaml(monkeypatch):
    """analyse.py imports duckdb_rerun on a python3 without PyYAML."""
    import importlib
    monkeypatch.setitem(sys.modules, "yaml", None)  # `import yaml` raises ImportError
    for mod in ("duckdb_rerun", "stage"):
        monkeypatch.delitem(sys.modules, mod, raising=False)
    assert hasattr(importlib.import_module("duckdb_rerun"), "load")


def test_the_smoke_takes_its_benchmark_from_smoke_from_and_probes_nemo_too():
    """A second sweep's cache is empty until its chain stages, so its smoke reads the first
    sweep's staged benchmark (SMOKE_FROM, README "Setting up a second sweep"); Nemo is probed
    with `--materialize`, as in its prescreen, and needs no planning value."""
    sh = (SCRIPTS / "duckdb_rerun_smoke.sh").read_text()
    assert 'FROM=${SMOKE_FROM:-$W}/cache/kermit/benchmarks' in sh
    assert 'cp -al "$FROM/$b"' in sh and '"$B-cb-nemo"' in sh.split("for b in", 1)[1].splitlines()[0]
    assert 'probe nemo "$B-cb-nemo" --materialize' in sh and '--arm-flags="${3:-}"' in sh
    assert '(r["planning_s"] is not None or cell == "nemo")' in sh
