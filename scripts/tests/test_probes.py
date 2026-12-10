"""sweep.probes against prescreen.sh's probes before the tiers (2026-11-18), restated here
loop by loop, and sweep.prescreen_minutes on synthetic pilot rows."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sweep import (CELLS, OPTS, PAPER, PAPER_ABLATION, PROBE_START_S, QUERY_TIMEOUT_S, SCALE,  # noqa: E402
                   SCALE_EST_MIN, SCALE_STAGES, TIERS, WORKLOADS, prescreen_minutes, probes,
                   tag_of, unit_tier)

OLD_TAGS = ["wd", "lubm", "ox", "rmat", "h2o", "snap", "job"]
RT = "--ds-config root-capacity=tuples"


def reference():
    """prescreen.sh's loops as they stood on 2026-11-18, as (bench, cell, opt, arm, flags)."""
    names = {t: [n for n, _ in WORKLOADS[t]] for t in OLD_TAGS}
    every = [n for t in OLD_TAGS for n in names[t]]
    ref = []
    for t in OLD_TAGS:
        for o in OPTS:
            for c in ("tree", "column", "hash"):
                ref += [(f"{n}-pre", c, o, "default", "") for n in names[t]]
    ref += [(f"{n}-pre", "index", "cost-based", "default", "") for n in every]
    for n in every:
        ref += [(f"{n}-pre", "duckdb", "cost-based", "default", ""),
                (f"{n}-pre", "nemo", "cost-based", "default", "--materialize")]
    for n in ("sw-wd", "sw-lubm"):
        ref += [(f"{n}-pre", c, "cost-based", "seek-linear", "--ds-layout-seek linear")
                for c in ("tree", "column")]
    for n in ("sw-h2o", "sw-h2o-sorted"):
        b = f"{n}-pre"
        ref += [(b, "tree", "cost-based", "parallel8", "--ds-build tree-trie=parallel:8"),
                (b, "column", "cost-based", "incremental", "--ds-build column-trie=incremental"),
                (b, "hash", "cost-based", "incremental", "--ds-build hash-trie=incremental"),
                (b, "hash", "cost-based", "radix8", "--ds-build hash-trie=radix:8"),
                (b, "hash", "cost-based", "parallel8", "--ds-build hash-trie=parallel:8"),
                (b, "hash", "cost-based", "root-tuples", RT),
                (b, "hash", "cost-based", "presized8", f"{RT} --ds-build hash-trie=presized:8"),
                (b, "hash", "cost-based", "alg2",
                 "--ds-config root-capacity=tuples,child-capacity=tuples,load-factor=0.8"),
                (b, "hash", "cost-based", "pruning-on", "--ds-layout-pruning on"),
                (b, "hash", "cost-based", "lazy", "--ds-layout-expansion lazy"),
                (b, "hash", "cost-based", "fxhash", "--ds-layout-hasher fxhash")]
    ref += [(f"{n}-pre", "hash", "cost-based", "keys", "--ds-layout-levels keys") for n in every]
    ref += [(f"{n}-pre", "hash", "cost-based", PAPER[1], PAPER[2]) for n in every]
    for _, g, f in PAPER_ABLATION:
        ref += [(f"{n}-pre", "hash", "cost-based", g, f) for n in names["rmat"]]
    for n in every:
        ref += [(f"{n}-pre", c, "cost-based", "materialize", "--materialize")
                for c in ("tree", "column", "hash", "index")]
    return ref


def key(p):
    return (p.bench, p.cell, p.opt, p.arm, p.flags)


def test_no_probe_is_in_two_tiers():
    got = [key(p) for t in TIERS for p in probes(t)]
    assert len(got) == len(set(got))


def test_the_tiers_cover_todays_prescreen_and_add_only_the_new_probes():
    got = {key(p) for t in TIERS for p in probes(t)}
    card = {("sw-wd-pre", c, "cardinality", "default", "") for c in CELLS}
    lsqb = {(f"{n}-pre", c, "cost-based", "default", "") for n, _ in WORKLOADS["lsqb"]
            for c in ("tree", "column", "hash", "index")}
    assert got == set(reference()) | card | lsqb


def test_each_tier_keeps_todays_order():
    ref = reference()
    for t in TIERS:
        mine = [key(p) for p in probes(t) if p.opt != "cardinality" and not p.bench.startswith("sw-lsqb-")]
        assert mine == [k for k in ref if k in set(mine)]


def test_cardinality_probes_go_to_their_own_file():
    card = [p for p in probes(2) if p.opt == "cardinality"]
    assert len(card) == 3 and {p.out for p in card} == {"prescreen/cardinality.jsonl"}
    assert {p.out for t in TIERS for p in probes(t) if p.opt != "cardinality"} == {"prescreen/probe.jsonl"}


def test_prescreen_minutes(tmp_path, capsys):
    assert prescreen_minutes(3, tmp_path) == 0.0  # no pilot rows: no estimate
    rows = [{"label": "pre", "bench": "sw-wd-pre", "cell": "tree", "optimiser": "cost-based",
             "arm": "seek-linear", "query": "q1", "status": "verified", "interval_s": 30.0},
            {"label": "pre", "bench": "sw-wd-pre", "cell": "tree", "optimiser": "cost-based",
             "arm": "seek-linear", "query": "q2", "status": "timeout"},
            {"label": "pre", "bench": "sw-wd-pre", "cell": "tree", "optimiser": "cost-based",
             "arm": "seek-linear", "query": "calib", "status": "verified", "interval_s": 99.0}]
    (tmp_path / "probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    n = len(probes(3))
    assert prescreen_minutes(3, tmp_path) == round((n * PROBE_START_S + 30.0 + QUERY_TIMEOUT_S) / 60, 1)
    assert "have no pilot rows" in capsys.readouterr().err


def test_each_guard_lands_in_its_arms_tier():
    """A guard probe's tier is the tier of the make_plan.py arm it guards (make_plan.GUARD):
    a wrong unit arm in `probes` keeps the tiers disjoint, so only this catches it."""
    import make_plan
    arms = {k if isinstance(k, str) else k[0] for k in make_plan.GUARD}
    for t in TIERS:
        for p in probes(t):
            if p.opt == "cardinality":
                continue
            if p.arm == "default":
                arm = "default"
            else:
                (arm,) = [a for a in arms if make_plan.guard_of(a, p.cell) == p.arm]
            assert unit_tier(tag_of(p.bench), p.cell, arm) == t, (p, arm)


def test_scale_stages_name_the_scale_candidates():
    stages = [(c, b) for t in SCALE_STAGES for c, b in SCALE_STAGES[t]]
    assert sorted(c for c, _ in stages) == sorted(SCALE) == sorted(SCALE_EST_MIN)
    assert all(b == SCALE[c][0][0] for c, b in stages)


SCRIPTS = Path(__file__).resolve().parents[1]


def test_probe_passes_the_materialize_limit(monkeypatch, tmp_path):
    """Every `bench probe` carries sweep.MATERIALIZE_MAX_BYTES (the user, 2026-12-08), with or
    without the arm's `--materialize`: kermit's default (4 GiB) skipped Nemo on R-MAT answers
    the benchmark node holds."""
    import probe
    from sweep import MATERIALIZE_MAX_BYTES
    seen = []

    class Stop(Exception):
        pass

    def fake_popen(cmd, **_kw):
        seen.append(cmd)
        raise Stop

    monkeypatch.setattr(probe.subprocess, "Popen", fake_popen)
    for flags in ([], ["--materialize"]):
        try:
            probe.invoke("kermit", "sw-wd-pre", "tree", "cost-based", flags, None, 1.0,
                         tmp_path / "report.json")
        except Stop:
            pass
    assert len(seen) == 2
    for cmd in seen:
        i = cmd.index("--materialize-max-bytes")
        assert cmd[i + 1] == str(MATERIALIZE_MAX_BYTES)
        assert cmd.index("probe") < i  # a flag of the subcommand, after `probe <bench>`


def test_shell_scripts_read_the_limits_from_sweep():
    """prescreen.sh's default watchdog is sweep.QUERY_TIMEOUT_S, not a literal; run_bench.sh
    passes sweep.MATERIALIZE_MAX_BYTES to every `bench run`; R-MAT's watchdog stays the longer."""
    from sweep import RMAT_TIMEOUT_S
    pre = (SCRIPTS / "prescreen.sh").read_text()
    assert "PROBE_TIMEOUT:-$QUERY_TIMEOUT}" in pre and "QUERY_TIMEOUT_S" in pre
    run = (SCRIPTS / "run_bench.sh").read_text()
    assert "MATERIALIZE_MAX_BYTES" in run and '--materialize-max-bytes "$MAT_MAX"' in run
    assert RMAT_TIMEOUT_S >= QUERY_TIMEOUT_S


def test_probe_defaults_to_the_benchmarks_watchdog(monkeypatch, tmp_path):
    """With no --timeout (run_bench.sh's side steps pass none), probe.py takes the watchdog
    the prescreen gave the benchmark: 900 s for R-MAT (the pilot on the node, 2026-12-09, lost
    R-MAT side steps of 380-470 s to the 300 s default)."""
    import probe
    from sweep import RMAT_TIMEOUT_S, watchdog_s
    seen = []

    class Stop(Exception):
        pass

    def fake_invoke(kermit, bench, cell, opt, flags, only, timeout, report):
        seen.append(timeout)
        raise Stop

    monkeypatch.setattr(probe, "invoke", fake_invoke)
    monkeypatch.setattr(probe, "bench_queries", lambda bench: ["calib", "q1"])
    for bench, extra in (("sw-rmat-graph500-s14-cb-side", []), ("sw-wd-cb-side", []),
                         ("sw-rmat-graph500-s14-cb-side", ["--timeout", "5"])):
        monkeypatch.setattr(sys, "argv", ["probe.py", "kermit", bench, "tree", "cost-based",
                                          str(tmp_path / "out.jsonl"), "--label", "t", *extra])
        try:
            probe.main()
        except Stop:
            pass
    assert seen == [RMAT_TIMEOUT_S, QUERY_TIMEOUT_S, 5.0]
    assert watchdog_s("sw-rmat-mild-s20-pre") == RMAT_TIMEOUT_S
    assert watchdog_s("sw-h2o-pre") == QUERY_TIMEOUT_S


def test_a_cell_runs_queries_another_cell_timed_out_on(monkeypatch, tmp_path):
    """A query that timed out, or was skipped, on another cell still runs on this one: the
    cross-structure skip rule hid results (the pilot, 2026-12-10: ColumnTrie fastest where
    TreeTrie timed out; HashTrie `incremental` never measured after ColumnTrie's timed out).
    A cell skips only what it has already recorded under its own key."""
    import probe
    seen = []

    class Stop(Exception):
        pass

    def fake_invoke(kermit, bench, cell, opt, flags, only, timeout, report):
        seen.append(only)
        raise Stop

    monkeypatch.setattr(probe, "invoke", fake_invoke)
    monkeypatch.setattr(probe, "bench_queries", lambda bench: ["calib", "q1"])
    out = tmp_path / "out.jsonl"
    key = {"label": "t", "bench": "sw-wd-pre", "optimiser": "cost-based", "arm": "default"}
    out.write_text("".join(
        json.dumps({**key, "cell": cell, "query": "q1", "status": status}) + "\n"
        for cell, status in (("tree", "timeout"), ("column", "skipped"))))
    monkeypatch.setattr(sys, "argv", ["probe.py", "kermit", "sw-wd-pre", "hash", "cost-based",
                                      str(out), "--label", "t"])
    try:
        probe.main()
    except Stop:
        pass
    assert seen == [None], "one invocation over the whole benchmark, q1 included"
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert not [r for r in rows if r["cell"] == "hash"], "no skipped row for the hash cell"
