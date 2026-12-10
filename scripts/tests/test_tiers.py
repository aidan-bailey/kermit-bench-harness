"""The tier table (sweep.unit_tier) against the tier contents of kermit's
docs/specs/2026-11-18-thesis-sweep-tiers-design.md, section 1."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from sweep import INDEX, PAPER, PAPER_ABLATION, WORKLOAD_TIER, WORKLOADS, is_k_arm, unit_tier  # noqa: E402

PP = PAPER[0]  # the paper unit's arm
LE, LE_SP = (arm for arm, _, _ in PAPER_ABLATION)
T1 = ("rmat", "wd", "job", "h2o")
FOUR = ("tree", "column", "hash", INDEX)

CASES = [
    # Tier 1: the four cells, `e2e`, the K sweep and the paper unit on the tier-1 workloads, replicate 1.
    ("tri", "tree", "default", 1, 1),
    *[(t, c, "default", 1, 1) for t in T1 for c in FOUR],
    *[(t, c, "e2e", 1, 1) for t in T1 for c in FOUR],
    ("rmat", "column", "k16", 1, 1),
    ("wd", INDEX, "k1", 1, 1),
    *[(t, "hash", PP, 1, 1) for t in T1],
    # Nemo and its `mat` units: tier 1 on R-MAT, WatDiv and H2O, tier 2 on JOB, else tier 3.
    *[(t, "nemo", "default", 1, 1) for t in ("rmat", "wd", "h2o")],
    *[(t, "tree", "mat", 1, 1) for t in ("rmat", "wd", "h2o")],
    ("job", "nemo", "default", 1, 2),
    ("job", INDEX, "mat", 1, 2),
    *[(t, "nemo", "default", 1, 3) for t in ("lubm", "snap", "ox")],
    *[(t, "hash", "mat", 1, 3) for t in ("lubm", "snap", "ox")],
    # Tier 2.
    *[(t, c, "default", r, 2) for t in ("rmat", "wd") for c in ("tree", INDEX) for r in (2, 3)],
    ("rmat", "hash", "k4", 2, 2),
    ("wd", "column", "k8", 3, 2),
    ("rmat", "hash", PP, 3, 2),
    *[(t, "duckdb", "default", 1, 2) for t in T1],
    ("rmat", "hash", LE, 1, 2),
    ("rmat", "hash", LE_SP, 2, 2),
    *[(t, "hash", "al", 1, 2) for t in (*T1, "lubm", "snap")],
    ("h2o", "tree", "p8", 1, 2),
    ("h2o", "hash", "p8", 1, 2),
    ("h2o", "hash", "ps8", 1, 2),
    *[(t, c, a, 1, 2) for t in ("lubm", "snap")
      for c, a in (("tree", "default"), (INDEX, "default"), ("hash", "e2e"), ("hash", PP))],
    # Tier 3.
    *[(t, c, a, 1, 3) for t, c, a in (
        ("wd", "tree", "sl"), ("wd", "column", "sb"), ("lubm", "hash", "pr"), ("wd", "hash", "lz"),
        ("wd", "hash", "fx"), ("wd", "hash", "rt"), ("wd", "hash", "ps8"), ("lubm", "hash", "a2"),
        ("h2o", "column", "inc"), ("h2o", "hash", "inc"), ("h2o", "hash", "r8"), ("h2o", "hash", "rt"),
        ("h2o", "hash", "a2"), ("h2o", "hash", "pr"), ("h2o", "hash", "lz"), ("h2o", "hash", "fx"))],
    ("wd", "tree", "sl", 2, 3),  # WatDiv's arms run in replicates 1-2: tier 3 both times
    *[("ox", c, a, 1, 3) for c, a in (("tree", "default"), (INDEX, "default"), ("hash", "e2e"),
                                      ("hash", PP), ("hash", "al"), ("duckdb", "default"))],
    *[(t, "duckdb", "default", 1, 3) for t in ("lubm", "snap")],
    *[("lsqb", c, "default", 1, 3) for c in FOUR],
    ("lsqb", "hash", "e2e", 1, 3),
]


@pytest.mark.parametrize("tag,cell,arm,rep,tier", CASES)
def test_unit_tier(tag, cell, arm, rep, tier):
    assert unit_tier(tag, cell, arm, rep) == tier


@pytest.mark.parametrize("cell,arm", [("hash", PP), ("hash", "al"), ("tree", "mat"),
                                      ("nemo", "default"), ("duckdb", "default")])
def test_lsqb_runs_the_four_cells_and_e2e_only(cell, arm):
    assert unit_tier("lsqb", cell, arm) is None


def test_every_workload_has_a_tier():
    assert set(WORKLOAD_TIER) == {*WORKLOADS, "tri"}


def test_k_arms():
    assert is_k_arm("k1") and is_k_arm("k256")
    assert not is_k_arm("ky") and not is_k_arm("al") and not is_k_arm("k") and not is_k_arm("default")


def test_every_arm_make_plan_plans_has_its_tier():
    """The arm lists make_plan.py plans from, each on the workloads it runs on: a misspelt arm
    name would fall through to tier 3 and fail here."""
    import make_plan

    def tiers(tag, units):
        return {(cell, arm): unit_tier(tag, cell, arm) for cell, arm, _ in units}

    for tag in ("wd", "lubm"):
        assert tiers(tag, make_plan.ITER_ARMS) == {
            (c, a): 2 if a == "al" else 3 for c, a, _ in make_plan.ITER_ARMS}
    assert tiers("h2o", make_plan.H2O_ARMS) == {
        (c, a): 2 if a in ("al", "p8", "ps8") else 3 for c, a, _ in make_plan.H2O_ARMS}
    for tag in ("snap", "job", "rmat"):
        assert tiers(tag, make_plan.LEVELS_ARMS) == {("hash", "al"): 2}
    assert tiers("ox", make_plan.LEVELS_ARMS) == {("hash", "al"): 3}
    assert tiers("rmat", make_plan.PAPER_ABLATION_ARMS) == {
        ("hash", a): 2 for _, a, _ in make_plan.PAPER_ABLATION_ARMS}
    for tag in make_plan.TAGS:
        w = WORKLOAD_TIER[tag]
        assert tiers(tag, [make_plan.PAPER_UNIT]) == {("hash", PP): None if tag == "lsqb" else w}
        assert unit_tier(tag, "tree", "e2e") == w
        assert unit_tier(tag, "tree", "mat") == (
            None if tag == "lsqb" else 1 if tag in ("rmat", "wd", "h2o") else 2 if tag == "job" else 3)
