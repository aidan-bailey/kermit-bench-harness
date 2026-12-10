"""select_queries.frozen_changes: a later tier may add sets, never move one a lower tier timed."""

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from select_queries import frozen_changes  # noqa: E402


def own(criterion=(), side=()):
    return {"criterion": list(criterion), "side": list(side), "excluded": {}, "dropped": None}


def bench(criterion):
    """A benchmark's sets; an empty `criterion` (and nothing excluded) means no probe reached it."""
    return {"cells": ["tree", "column", "hash"], "dropped_cells": {},
            "by_opt": {"cost-based": {"criterion": list(criterion), "side": [], "excluded": {}}},
            "index": own(criterion), "engines": {"duckdb": own(), "nemo": own(criterion)}}


def sets():
    return {"wd": {"benches": {"sw-wd": bench(["q1"])},
                   "arms": {"sw-wd|hash|paper8": {"keep": True}}},
            "lubm": {"benches": {"sw-lubm": bench([])}, "arms": {}}}


def test_adding_a_later_tiers_sets_changes_nothing_frozen():
    old, new = sets(), sets()
    new["wd"]["benches"]["sw-wd"]["engines"]["duckdb"] = own(["q1"])  # tier 2's engine
    new["wd"]["arms"]["sw-wd|hash|all-levels"] = {"keep": True}      # tier 2's arm
    new["lubm"]["benches"]["sw-lubm"] = bench(["q7"])                  # an unreached bench
    new["lubm"]["benches"]["sw-lubm"]["cells"] = ["tree", "column"]
    assert frozen_changes(old, new) == []


def test_a_moved_set_or_arm_is_reported():
    old, new = sets(), copy.deepcopy(sets())
    new["wd"]["benches"]["sw-wd"]["by_opt"]["cost-based"]["criterion"] = ["q1", "q2"]
    new["wd"]["benches"]["sw-wd"]["cells"] = ["tree", "column"]
    new["wd"]["arms"]["sw-wd|hash|paper8"] = {"keep": False}
    got = frozen_changes(old, new)
    assert len(got) == 3
    assert any("cells" in d for d in got) and any("criterion" in d for d in got)
    assert any("paper8" in d for d in got)

import json  # noqa: E402
import os  # noqa: E402
import subprocess  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "select_queries.py"


def test_every_kind_of_timed_set_is_frozen():
    old = sets()
    old["wd"]["benches"]["sw-wd"]["by_opt"]["cost-based"]["side"] = ["q9"]
    old["lubm"]["benches"]["sw-lubm"]["by_opt"]["cost-based"]["excluded"] = {"q3": "timeout"}
    new = copy.deepcopy(old)
    new["wd"]["benches"]["sw-wd"]["engines"]["nemo"]["criterion"] = []       # an engine's set
    new["wd"]["benches"]["sw-wd"]["by_opt"]["cost-based"]["side"] = []       # a side set
    new["lubm"]["benches"]["sw-lubm"]["cells"] = ["tree"]                     # reached by exclusions only
    del new["wd"]["arms"]["sw-wd|hash|paper8"]                                 # an arm decision gone
    got = frozen_changes(old, new)
    assert len(got) == 4, got
    assert any("nemo" in d for d in got) and any("side" in d for d in got)
    assert any("sw-lubm: cells" in d for d in got) and any("paper8" in d for d in got)


def test_a_benchmark_that_left_the_workloads_is_reported():
    new = sets()
    del new["wd"]["benches"]["sw-wd"]
    assert any("no longer a benchmark" in d for d in frozen_changes(sets(), new))


def run_select(run, tier):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "--tier", str(tier)],
                          env={**os.environ, "SWEEP_RUN": str(run)}, capture_output=True, text=True)


def test_a_moved_set_exits_4_and_writes_nothing(tmp_path):
    (tmp_path / "prescreen").mkdir()
    (tmp_path / "prescreen/probe.jsonl").write_text("")  # no rows: every set comes out empty
    (tmp_path / "queries-t1.json").write_text(json.dumps({"wd": sets()["wd"]}))  # sw-wd had q1
    r = run_select(tmp_path, 2)
    assert r.returncode == 4, r.stdout + r.stderr
    assert "criterion" in r.stdout, r.stdout
    assert not (tmp_path / "queries-t2.json").exists() and not (tmp_path / "queries.json").exists()


def test_a_wrong_count_exits_3_and_writes_nothing(tmp_path):
    (tmp_path / "prescreen").mkdir()
    row = {"label": "pre", "bench": "sw-wd-pre", "cell": "tree", "optimiser": "cost-based",
           "arm": "default", "query": "q1", "status": "wrong", "build_s": 0.1, "count_s": 0.1}
    (tmp_path / "prescreen/probe.jsonl").write_text(json.dumps(row) + "\n")
    r = run_select(tmp_path, 1)
    assert r.returncode == 3, r.stdout + r.stderr
    assert not any((tmp_path / f).exists() for f in ("queries-t1.json", "queries.json", "ksweep.json"))
