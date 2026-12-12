"""ksweep.py: crossing pairs, K values, the picks, R-MAT linking and the measured crossover."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ksweep import (crossing_pairs, crossings, crossover, k_star, k_values, select,  # noqa: E402
                    spread)


def test_a_pair_crosses_when_one_builds_and_the_other_iterates_faster():
    pairs = crossing_pairs({"tree": (1.0, 1.0), "hash": (2.0, 0.5)})
    assert pairs == [{"a": "tree", "b": "hash", "k_star": 2.0}]


def test_a_cell_winning_both_phases_crosses_nothing():
    assert crossing_pairs({"tree": (2.0, 1.0), "column": (1.0, 0.5)}) == []


def test_differences_under_the_noise_floor_do_not_count():
    assert crossing_pairs({"tree": (1.0, 1.0), "hash": (1.1, 0.5)}) == []  # build 9 % apart


def test_k_star_is_none_for_equal_iterations():
    assert k_star(1.0, 0.5, 2.0, 0.5) is None


def test_k_values_span_a_factor_of_four_around_k_star():
    assert k_values([{"a": "t", "b": "h", "k_star": 10.0}]) == [1, 4, 8, 16, 32]
    assert k_values([{"a": "t", "b": "h", "k_star": 2.0}]) == [1, 2, 4, 8]


def test_spread_takes_the_ends_and_the_middle():
    assert spread(list("abcde"), 3) == ["a", "c", "e"]
    assert spread(list("abcd"), 1) == ["c"]
    assert spread(list("ab"), 3) == ["a", "b"]


def test_crossover_interpolates_in_log_k():
    assert math.isclose(crossover([(1, 2.0), (4, 0.5)]), 4 ** (2 / 3))
    assert crossover([(1, 2.0), (4, 1.5)]) is None
    assert crossover([(1, 1.0), (4, 0.5)]) == 1.0
    assert crossover([(1, 2.0), (4, 1.5), (16, 1.0)]) == 16.0


def test_crossings_lists_each_pass_through_1_with_its_direction():
    assert crossings([(1, 2.0), (4, 0.5)]) == [-1]
    assert crossings([(1, 0.5), (4, 2.0)]) == [1]
    assert crossings([(1, 2.0), (4, 1.5)]) == []
    # A noisy curve: falls through 1, then rises back (the 2026-11-18 validation's JOB 1 1c
    # index/tree), and its first and last ratios lie on the same side.
    assert crossings([(1, 1.2), (2, 0.9), (4, 1.1)]) == [-1, 1]
    assert crossings([(1, 1.2), (2, 0.9), (4, 1.1), (8, 0.8)]) == [-1, 1, -1]
    # A ratio of exactly 1 between two sides is one crossing; a touch of 1 is none.
    assert crossings([(1, 2.0), (2, 1.0), (4, 0.5)]) == [-1]
    assert crossings([(1, 2.0), (2, 1.0), (4, 1.5)]) == []
    assert crossings([]) == []


def sets_with(rmat):
    empty = {"benches": {}, "arms": {}}
    return {"rmat": {"benches": rmat, "arms": {}}, "wd": empty, "job": empty, "h2o": empty}


def bench(criterion):
    return {"cells": ["tree", "column", "hash"], "index": {"criterion": []},
            "by_opt": {"cost-based": {"criterion": criterion}}}


def test_select_picks_a_crossing_query_and_links_its_other_rmat_scales():
    rec = {}
    for b, (tb, ti, hb, hi) in {"sw-rmat-uniform-s12": (1.0, 1.0, 2.0, 0.5),
                                "sw-rmat-uniform-s16": (4.0, 4.0, 5.0, 3.0),
                                "sw-rmat-mild-s12": (1.0, 1.0, 1.0, 1.0)}.items():
        for c, bs, it in (("tree", tb, ti), ("column", tb, ti), ("hash", hb, hi)):
            rec[(b, c, "cost-based", "default", "triangle")] = {"build_s": bs, "count_s": it}
    sets = sets_with({b: bench(["triangle"]) for b in
                      ("sw-rmat-uniform-s12", "sw-rmat-uniform-s16", "sw-rmat-mild-s12")})
    got = select(rec, sets, 3)
    by = {(e["bench"], e["query"]): e for e in got["entries"]}
    pick = by[("sw-rmat-uniform-s12", "triangle")]
    assert pick["cells"] == ["tree", "column", "hash"] and pick["ks"] == [1, 2, 4, 8]
    assert pick["linked_from"] is None
    link = by[("sw-rmat-uniform-s16", "triangle")]  # crosses at K* = 1 there: out of range
    assert link["linked_from"] == "sw-rmat-uniform-s12" and link["ks"] == pick["ks"]
    assert "sw-rmat-uniform-s16|triangle" not in got["rejected"]
    assert ("sw-rmat-mild-s12", "triangle") not in by  # another skew, and no crossing pair
    assert got["rejected"]["sw-rmat-mild-s12|triangle"] == "no crossing pair"


def test_the_iteration_gap_needs_the_noise_floor_too():
    assert crossing_pairs({"tree": (1.0, 1.0), "hash": (2.0, 0.9)}) == []  # iteration 10 % apart


def test_the_noise_floor_is_a_share_of_the_slower_time():
    # build 1.0 against 1.24: 0.24 is under 20 % of 1.24, though over 20 % of 1.0
    assert crossing_pairs({"tree": (1.0, 1.0), "hash": (1.24, 0.5)}) == []
    # iteration 1.0 against 0.81: 0.19 is under 20 % of 1.0, though over 20 % of 0.81
    assert crossing_pairs({"tree": (1.0, 1.0), "hash": (2.0, 0.81)}) == []


def wd_sets(benches):
    empty = {"benches": {}, "arms": {}}
    return {"rmat": empty, "wd": {"benches": benches, "arms": {}}, "job": empty, "h2o": empty}


def test_the_cap_spreads_the_picks_over_k_star():
    # tree and column build 1, iterate 1; hash builds 1 + 0.5 K, iterates 0.5: K* = K.
    rec, ks = {}, {"q2": 2.0, "q4": 4.0, "q8": 8.0, "q16": 16.0, "q512": 512.0}
    for q, k in ks.items():
        for c, b, i in (("tree", 1.0, 1.0), ("column", 1.0, 1.0), ("hash", 1.0 + 0.5 * k, 0.5)):
            rec[("sw-wd", c, "cost-based", "default", q)] = {"build_s": b, "count_s": i}
    for c in ("tree", "column", "hash"):
        rec[("sw-wd", c, "cost-based", "default", "flat")] = {"build_s": 1.0, "count_s": 1.0}
    sets = wd_sets({"sw-wd": bench([*ks, "flat"])})
    three = select(rec, sets, 3)
    assert [e["query"] for e in three["entries"]] == ["q2", "q8", "q16"]
    assert three["rejected"]["sw-wd|q4"] == "over the cap"
    assert three["rejected"]["sw-wd|q512"].startswith("K* out of range")
    assert three["rejected"]["sw-wd|flat"] == "no crossing pair"
    assert [e["query"] for e in select(rec, sets, 1)["entries"]] == ["q8"]


def test_a_cell_without_a_time_takes_no_part():
    rec = {("sw-wd", "tree", "cost-based", "default", "q"): {"build_s": 1.0, "count_s": 1.0},
           ("sw-wd", "column", "cost-based", "default", "q"): {"build_s": 1.0, "count_s": 1.0},
           ("sw-wd", "hash", "cost-based", "default", "q"): {"build_s": 3.0, "count_s": None}}
    got = select(rec, wd_sets({"sw-wd": bench(["q"])}), 3)
    assert got["entries"] == [] and got["rejected"]["sw-wd|q"] == "no crossing pair"


def test_a_link_where_the_picks_pair_did_not_run_is_skipped():
    rec = {}
    for c, b, i in (("tree", 1.0, 1.0), ("column", 1.0, 1.0), ("hash", 2.0, 0.5)):
        rec[("sw-rmat-uniform-s12", c, "cost-based", "default", "triangle")] = {"build_s": b, "count_s": i}
    for c in ("tree", "column"):
        rec[("sw-rmat-uniform-s20", c, "cost-based", "default", "triangle")] = {"build_s": 9.0, "count_s": 9.0}
    s20 = {**bench(["triangle"]), "cells": ["tree", "column"]}  # hash dropped at s20
    got = select(rec, sets_with({"sw-rmat-uniform-s12": bench(["triangle"]), "sw-rmat-uniform-s20": s20}), 3)
    assert [e["bench"] for e in got["entries"]] == ["sw-rmat-uniform-s12"]


def test_a_link_leaves_out_a_cell_without_a_time():
    rec = {}
    for c, b, i in (("tree", 1.0, 1.0), ("column", 1.0, 1.0), ("hash", 2.0, 0.5)):
        rec[("sw-rmat-uniform-s12", c, "cost-based", "default", "triangle")] = {"build_s": b, "count_s": i}
    for c, b, i in (("tree", 4.0, 4.0), ("column", 4.0, None), ("hash", 5.0, 3.0)):
        rec[("sw-rmat-uniform-s16", c, "cost-based", "default", "triangle")] = {"build_s": b, "count_s": i}
    sets = sets_with({b: bench(["triangle"]) for b in ("sw-rmat-uniform-s12", "sw-rmat-uniform-s16")})
    link = next(e for e in select(rec, sets, 3)["entries"] if e["bench"] == "sw-rmat-uniform-s16")
    assert link["cells"] == ["tree", "hash"]
    assert [(p["a"], p["b"]) for p in link["pairs"]] == [("tree", "hash")]
