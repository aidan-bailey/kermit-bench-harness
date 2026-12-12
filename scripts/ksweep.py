"""The K sweep's arithmetic (kermit docs/specs/2026-11-18-thesis-sweep-tiers-design.md,
section 3): which pairs of cells cross, at which K they are predicted to, which queries are
swept at which K, and where a measured end-to-end ratio crosses 1. select_queries.py writes
the selection (ksweep.json, tier 1), make_plan.py plans its steps, analyse.py measures them.

H5 predicts a crossover only where one cell builds faster and another iterates faster: with
build b and iteration i, a build plus K queries costs b_A + K i_A against b_B + K i_B, equal
at K* = (b_B - b_A) / (i_A - i_B)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sweep import CELLS, INDEX, K_NOISE, K_STAR_MAX, WORKLOAD_TIER, WORKLOADS  # noqa: E402

CELL_ORDER = [*CELLS, INDEX]


def k_star(b_a: float, i_a: float, b_b: float, i_b: float) -> float | None:
    """The K at which a build plus K queries costs the same on A and B; None when their
    iteration times are equal."""
    return None if i_a == i_b else (b_b - b_a) / (i_a - i_b)


def crossing_pairs(phases: dict[str, tuple[float, float]]) -> list[dict]:
    """`phases`: cell -> (build s, iteration s). Every ordered pair (A, B) where A builds and
    B iterates faster, each by at least K_NOISE of the larger time, with its K*."""
    cells = [c for c in CELL_ORDER if c in phases]
    out = []
    for a in cells:
        for b in cells:
            (ba, ia), (bb, ib) = phases[a], phases[b]
            if a != b and bb - ba >= K_NOISE * bb > 0 and ia - ib >= K_NOISE * ia > 0:
                out.append({"a": a, "b": b, "k_star": k_star(ba, ia, bb, ib)})
    return out


def k_values(pairs: list[dict]) -> list[int]:
    """K = 1 and every power of two within a factor of 4 of some pair's K*."""
    ks = {1}
    for p in pairs:
        k = 1
        while k <= 4 * p["k_star"]:
            if k >= p["k_star"] / 4:
                ks.add(k)
            k *= 2
    return sorted(ks)


def spread(items: list, cap: int) -> list:
    """At most `cap` (1 or 3) of `items`, which are sorted: the first, the middle and the
    last, or the middle alone."""
    assert cap in (1, 3), cap
    if len(items) <= cap:
        return list(items)
    idx = [len(items) // 2] if cap == 1 else sorted({0, len(items) // 2, len(items) - 1})
    return [items[i] for i in idx]


def rmat_skew(bench: str) -> str:
    """`sw-rmat-graph500-s14` -> `graph500`."""
    return bench.removeprefix("sw-rmat-").split("-s")[0]


def select(rec: dict, sets: dict, cap: int) -> dict:
    """The K sweep's queries. `rec`: select_queries.load()'s prescreen rows; `sets`: its query
    sets. Per tier-1 workload: the cost-based Criterion-set queries with a crossing pair whose
    K* is in (1, K_STAR_MAX], at most `cap` of them spread over their smallest K*; on R-MAT,
    also every other scale of a pick's skew where its query is in the Criterion set (linked:
    the pick's cells and K values, so the crossover is measured against scale too; a linked
    query leaves `rejected`). A linked pair's K* is that scale's own, which may be None (equal
    iterations) or at most 1 (no crossover in range there); a link where none of the pick's
    pairs ran is skipped."""
    entries, rejected = [], {}

    def phases(bench, q, cells):
        """cell -> (build s, iteration s), leaving out a cell whose probe lacks either time."""
        out = {}
        for c in cells:
            r = rec[(bench, c, "cost-based", "default", q)]
            if r["build_s"] is not None and r["count_s"] is not None:
                out[c] = (r["build_s"], r["count_s"])
        return out

    def cells_of(b, q):
        return [*b["cells"], *([INDEX] if q in b["index"]["criterion"] else [])]

    for tag in [t for t in WORKLOADS if WORKLOAD_TIER[t] == 1]:
        cands = []
        for bench, b in sets[tag]["benches"].items():
            for q in b["by_opt"]["cost-based"]["criterion"]:
                pairs = crossing_pairs(phases(bench, q, cells_of(b, q)))
                kept = [p for p in pairs if 1 < p["k_star"] <= K_STAR_MAX]
                if kept:
                    cands.append({"tag": tag, "bench": bench, "query": q, "pairs": kept})
                elif not pairs:
                    rejected[f"{bench}|{q}"] = "no crossing pair"
                else:
                    rejected[f"{bench}|{q}"] = "K* out of range: " + ", ".join(
                        f"{p['a']}/{p['b']} {p['k_star']:.3g}" for p in pairs)
        cands.sort(key=lambda c: (min(p["k_star"] for p in c["pairs"]), c["bench"], c["query"]))
        picks = spread(cands, cap)
        for c in cands:
            if c not in picks:
                rejected[f"{c['bench']}|{c['query']}"] = "over the cap"
        chosen = {(c["bench"], c["query"]) for c in picks}
        for c in picks:
            cells = [x for x in CELL_ORDER if any(x in (p["a"], p["b"]) for p in c["pairs"])]
            entries.append({**c, "cells": cells, "ks": k_values(c["pairs"]), "linked_from": None})
        if tag != "rmat":
            continue
        for pick in [e for e in entries if e["tag"] == "rmat" and e["linked_from"] is None]:
            q = pick["query"]
            for bench, b in sets[tag]["benches"].items():
                if ((bench, q) in chosen or rmat_skew(bench) != rmat_skew(pick["bench"])
                        or q not in b["by_opt"]["cost-based"]["criterion"]):
                    continue
                cells = [x for x in pick["cells"] if x in cells_of(b, q)]
                ph = phases(bench, q, cells)
                cells = [x for x in cells if x in ph]  # a cell without a time is not swept
                pairs = [{"a": p["a"], "b": p["b"], "k_star": k_star(*ph[p["a"]], *ph[p["b"]])}
                         for p in pick["pairs"] if p["a"] in ph and p["b"] in ph]
                if not pairs:
                    continue  # neither cell of any of the pick's pairs ran here: nothing to compare
                entries.append({"tag": tag, "bench": bench, "query": q, "pairs": pairs,
                                "cells": cells, "ks": pick["ks"], "linked_from": pick["bench"]})
                chosen.add((bench, q))
                rejected.pop(f"{bench}|{q}", None)  # linked: swept after all
    return {"entries": entries, "rejected": rejected}


def crossover(points: list[tuple[int, float]]) -> float | None:
    """The K where `ratio` (B's end_to_end / A's) crosses 1, linear in log K between
    neighbouring measured K values; None when it does not cross in range. `points`:
    [(K, ratio)], sorted by K."""
    for (k0, r0), (k1, r1) in zip(points, points[1:]):
        if r0 == 1:
            return float(k0)
        if (r0 - 1) * (r1 - 1) < 0:
            f = (1 - r0) / (r1 - r0)
            return math.exp(math.log(k0) + f * (math.log(k1) - math.log(k0)))
    if points and points[-1][1] == 1:
        return float(points[-1][0])
    return None


def crossings(points: list[tuple[int, float]]) -> list[int]:
    """Each pass of `ratio` through 1 along `points` ([(K, ratio)], sorted by K), in order: -1
    where it falls (H5's crossover, B overtaking A), +1 where it rises. `crossover` reports
    the first; a noisy curve may pass more than once. Ratios of exactly 1 are passed over, so
    1 between two sides is one crossing and a touch of 1 is none."""
    above = [r > 1 for _, r in points if r != 1]
    return [1 if b else -1 for a, b in zip(above, above[1:]) if a != b]
