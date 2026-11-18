"""ksweep.py: crossing pairs, K values, the picks, R-MAT linking and the measured crossover."""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ksweep import crossing_pairs, crossover, k_star, k_values, select, spread  # noqa: E402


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
