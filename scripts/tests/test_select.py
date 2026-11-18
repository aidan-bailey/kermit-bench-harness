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
    new["wd"]["arms"]["sw-wd|hash|keys"] = {"keep": True}            # tier 2's arm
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
