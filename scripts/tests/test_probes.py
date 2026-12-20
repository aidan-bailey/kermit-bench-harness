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
    ref += [(f"{n}-pre", "hash", "cost-based", "all-levels", "--ds-layout-levels all") for n in every]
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


def test_a_pilot_row_skipped_after_another_cells_timeout_counts_at_the_watchdog(tmp_path):
    """The pilot skipped a query on one cell when another cell timed out on it; the thesis
    prescreen runs every cell on its own watchdog (KERMI-1), so the tier gate counts such a
    row as a timeout, not as nothing."""
    rows = [{"label": "pre", "bench": "sw-wd-pre", "cell": "tree", "optimiser": "cost-based",
             "arm": "seek-linear", "query": "q1", "status": "skipped", "mode": "skip"}]
    (tmp_path / "probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert prescreen_minutes(3, tmp_path) == round(
        (len(probes(3)) * PROBE_START_S + QUERY_TIMEOUT_S) / 60, 1)


def test_a_materialize_the_pilot_skipped_counts_one_build_one_count_and_twice_the_count(tmp_path):
    """The pilot's 4 GiB limit skipped some materializes that the thesis's MATERIALIZE_MAX_BYTES
    runs; such a row's interval ends at the skip line (0.0 beside a long count), so the tier
    gate counts the probe the thesis runs: B + t + 2t (the spec's M = 2t). A row the thesis
    limit still skips keeps its interval."""
    from sweep import MATERIALIZE_MAX_BYTES
    key = {"label": "pre", "bench": "sw-wd-pre", "cell": "tree", "optimiser": "cost-based",
           "arm": "seek-linear", "status": "verified", "interval_s": 0.0, "materialize_s": None}
    rows = [{**key, "query": "q1", "build_s": 4.0, "count_s": 100.0,
             "materialize_note": "skipped: 4396851328 bytes over 4294967296"},
            {**key, "query": "q2", "build_s": 4.0, "count_s": 100.0,
             "materialize_note": f"skipped: {MATERIALIZE_MAX_BYTES + 1} bytes over "
                                 f"{MATERIALIZE_MAX_BYTES}"}]
    (tmp_path / "probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert prescreen_minutes(3, tmp_path) == round(
        (len(probes(3)) * PROBE_START_S + 4.0 + 3 * 100.0) / 60, 1)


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


def test_probe_takes_another_limit_and_records_it(monkeypatch, tmp_path):
    """`--materialize-max-bytes` (the over-limit re-run, KERMI-3) reaches every `bench probe`,
    the single-query retries included, and every row records the limit it ran under; without
    it the limit and the rows' record are sweep.MATERIALIZE_MAX_BYTES."""
    import probe
    from sweep import MATERIALIZE_MAX_BYTES
    seen = []

    def fake_invoke(kermit, bench, cell, opt, flags, only, timeout, report, mat_max=None):
        seen.append(mat_max)
        return [], {"exit": -9, "timed_out": False, "wall_s": 1.0, "max_rss_mb": 1.0,
                    "wrong": False, "panicked": False, "tail": ""}

    monkeypatch.setattr(probe, "invoke", fake_invoke)
    monkeypatch.setattr(probe, "bench_queries", lambda bench: ["calib", "q1"])
    for label, extra, want in (("a", ["--materialize-max-bytes", str(192 * 2**30)], 192 * 2**30),
                               ("b", [], MATERIALIZE_MAX_BYTES)):
        out = tmp_path / f"{label}.jsonl"
        monkeypatch.setattr(sys, "argv", ["probe.py", "kermit", "sw-wd-ol", "nemo", "cost-based",
                                          str(out), "--label", label, *extra])
        probe.main()
        rows = [json.loads(l) for l in out.read_text().splitlines()]
        assert rows and all(r["materialize_max_bytes"] == want for r in rows)
    # Per label: the whole-benchmark invocation (calib killed), then q1 alone.
    assert seen == [192 * 2**30] * 2 + [MATERIALIZE_MAX_BYTES] * 2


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

    def fake_invoke(kermit, bench, cell, opt, flags, only, timeout, report, **_kw):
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

    def fake_invoke(kermit, bench, cell, opt, flags, only, timeout, report, **_kw):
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



def test_the_hash_cell_defaults_to_keys():
    """Every HashTrie cell states its levels (KERMI-1, 2026-12-10): `keys`, kermit's default
    since then, so that no thesis row depends on kermit's default."""
    from sweep import CELL_ARGS, HASH_LEVELS, cell_args
    assert HASH_LEVELS == ["--ds-layout-levels", "keys"]
    assert cell_args("hash", []) == [*CELL_ARGS["hash"], *HASH_LEVELS]
    assert cell_args("hash", ["--ds-layout-pruning", "on"])[-2:] == HASH_LEVELS


def test_an_arms_levels_replace_the_cells():
    """clap refuses a repeated flag, so an arm's own `--ds-layout-levels` replaces the cell's:
    the `al` arm runs `all`, and the paper unit, which states `keys` itself, carries it once."""
    from sweep import PAPER, cell_args
    assert cell_args("hash", ["--ds-layout-levels", "all"]) == ["-i", "hash-trie", "-a", "hash-triejoin"]
    flags = PAPER[2].split()
    assert [*cell_args("hash", flags), *flags].count("--ds-layout-levels") == 1


def test_only_the_hash_cell_carries_levels():
    from sweep import CELL_ARGS, cell_args
    for cell in CELL_ARGS:
        if cell != "hash":
            assert cell_args(cell, []) == CELL_ARGS[cell], cell


def test_cell_args_subcommand():
    """run_bench.sh reads a step's cell arguments from `sweep.py cell-args CELL [FLAG ...]`."""
    import subprocess
    script = str(SCRIPTS / "sweep.py")

    def cell_args(*args):
        return subprocess.run([sys.executable, script, "cell-args", *args], capture_output=True,
                              text=True, check=True).stdout.strip()

    assert cell_args("hash", "--ds-layout-levels", "all") == "-i hash-trie -a hash-triejoin"
    assert cell_args("hash") == "-i hash-trie -a hash-triejoin --ds-layout-levels keys"
    assert cell_args("duckdb", "--materialize") == "--engine duckdb --engine-threads 1"


def test_an_arm_stating_its_levels_after_an_equals_sign_is_not_given_keys_too():
    """clap takes `--ds-layout-levels=all` as well as the two-token form, so an arm written
    either way states its own levels and the hash cell adds no `keys` (clap refuses a
    repeated flag, which would fail the step)."""
    from sweep import cell_args
    assert cell_args("hash", ["--ds-layout-levels=all"]) == ["-i", "hash-trie", "-a", "hash-triejoin"]


def test_every_python_call_in_the_plan_loop_reads_dev_null():
    """run_bench.sh's step loop reads plan.tsv on stdin (`done < "$PLAN"`), so a child that read
    stdin would silently eat plan steps: every `$PY` call in the loop reads /dev/null."""
    lines = (SCRIPTS / "run_bench.sh").read_text().replace("\\\n", " ").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("while IFS="))
    end = next(i for i, line in enumerate(lines) if line.startswith('done < "$PLAN"'))
    calls = [line for line in lines[start + 1:end] if "$PY " in line]
    assert len(calls) >= 2  # sweep.py cell-args and probe.py
    for line in calls:
        assert "< /dev/null" in line, line


def test_run_bench_takes_its_cell_args_from_sweep():
    """One table of cell arguments, sweep.CELL_ARGS: run_bench.sh's copy is gone."""
    run = (SCRIPTS / "run_bench.sh").read_text()
    assert "sweep.py cell-args" in run
    assert "declare -A CELL_ARGS" not in run


def test_probe_passes_the_cells_levels(monkeypatch, tmp_path):
    """`bench probe` gets the hash cell's `keys`, unless the arm states its own levels."""
    import probe
    seen = []

    class Stop(Exception):
        pass

    def fake_popen(cmd, **_kw):
        seen.append(cmd)
        raise Stop

    monkeypatch.setattr(probe.subprocess, "Popen", fake_popen)
    for flags in ([], ["--ds-layout-levels", "all"]):
        try:
            probe.invoke("kermit", "sw-wd-pre", "hash", "cost-based", flags, None, 1.0,
                         tmp_path / "report.json")
        except Stop:
            pass
    default, al = seen
    assert default[default.index("--ds-layout-levels") + 1] == "keys"
    assert al.count("--ds-layout-levels") == 1 and al[al.index("--ds-layout-levels") + 1] == "all"


def test_the_all_levels_guard_reads_the_pilots_default_hash_rows(tmp_path):
    """The pilot's hash cell ran `all` levels as its default, which is what the `all-levels`
    guard runs now (the hash cell's default became `keys`, 2026-12-10), so the tier gate's
    estimate reads the guard from the pilot's `default` hash rows (sweep.PILOT_ARMS) rather
    than counting it at PROBE_START_S."""
    from sweep import PILOT_ARMS
    assert PILOT_ARMS[("hash", "all-levels")] == "default"
    rows = [{"label": "pre", "bench": "sw-wd-pre", "cell": "hash", "optimiser": "cost-based",
             "arm": "default", "query": "q1", "status": "verified", "interval_s": 600.0}]
    (tmp_path / "probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    tier2 = probes(2)
    reading = [p for p in tier2 if (p.bench, p.cell, p.opt) == ("sw-wd-pre", "hash", "cost-based")
               and PILOT_ARMS.get((p.cell, p.arm), p.arm) == "default"]
    assert [p.arm for p in reading] == ["all-levels"]
    assert prescreen_minutes(2, tmp_path) == round(
        (len(tier2) * PROBE_START_S + 600.0 * len(reading)) / 60, 1)


def test_a_later_sweeps_prescreen_matches_every_probe_under_its_own_arm(tmp_path):
    """The second thesis sweep's gate reads the first sweep's prescreen (KERMI-19), whose rows
    name every arm as the probes do: its `all-levels` rows serve the `all-levels` guard (not
    its `keys` default's, as through PILOT_ARMS) and its `paper16*` rows the paper guards.
    The pilot's rows still map through PILOT_ARMS when they have none under the probe's arm."""
    from sweep import PAPER, PAPER_ABLATION
    key = {"label": "pre", "bench": "sw-wd-pre", "cell": "hash", "optimiser": "cost-based",
           "query": "q1", "status": "verified"}
    rows = [{**key, "arm": "default", "interval_s": 1.0},
            {**key, "arm": "all-levels", "interval_s": 600.0},
            *({**key, "arm": guard, "interval_s": 30.0} for _, guard, _ in (PAPER, *PAPER_ABLATION))]
    (tmp_path / "probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    for tier in (1, 2, 3):
        mine = [p for p in probes(tier) if (p.bench, p.cell, p.opt) == ("sw-wd-pre", "hash", "cost-based")]
        want = sum({"default": 1.0, "all-levels": 600.0}.get(p.arm, 30.0) for p in mine
                   if p.arm in {r["arm"] for r in rows})
        assert prescreen_minutes(tier, tmp_path) == round(
            (len(probes(tier)) * PROBE_START_S + want) / 60, 1), tier
    # The same configurations under the pilot's names: each guard reads its alias.
    pilot = tmp_path / "pilot"
    pilot.mkdir()
    rows = [{**key, "arm": "default", "interval_s": 600.0},
            *({**key, "arm": guard.replace("paper16", "paper8"), "interval_s": 30.0}
              for _, guard, _ in (PAPER, *PAPER_ABLATION))]
    (pilot / "probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    tier2 = probes(2)
    mine = [p for p in tier2 if (p.bench, p.cell, p.opt) == ("sw-wd-pre", "hash", "cost-based")]
    want = sum(600.0 if p.arm in ("default", "all-levels") else 30.0 for p in mine
               if p.arm in ("default", "all-levels") or p.arm.startswith("paper16"))
    assert prescreen_minutes(2, pilot) == round((len(tier2) * PROBE_START_S + want) / 60, 1)


def test_scale_probes_raise_duckdbs_memory_limit_only():
    """DuckDB's 8 GB default made it spill at H2O 1e9 (KERMI-1 pilot): the scale probes give
    it 320 GB, which fits under socket 0's memory binding beside kermit's loaded relations.
    The four kermit cells take no such flag (kermit refuses it without a DuckDB engine)."""
    text = (SCRIPTS / "scale_probe.sh").read_text()
    lines = [line for line in text.splitlines() if "probe \"$b-pre\"" in line]
    duckdb = [line for line in lines if " duckdb " in line]
    assert len(duckdb) == 1 and '"--engine-memory-limit 320GB"' in duckdb[0], lines
    others = [line for line in lines if line not in duckdb]
    assert others and all("--engine-memory-limit" not in line for line in others), lines
    assert all("duckdb" not in line.split("do", 1)[0] for line in others), lines


def test_youtube_stages_triangle_and_clique4(monkeypatch, tmp_path):
    """YouTube's path3 and cycle4 only time out at scale (the pilot), so the scale stage keeps
    triangle and clique4 (sweep.YOUTUBE_QUERIES), with their expected counts. It filters on the
    stage side, so data already generated with four queries still stages."""
    import stage
    from sweep import YOUTUBE_QUERIES
    assert YOUTUBE_QUERIES == ("triangle", "clique4")
    src = tmp_path / "snap-com-youtube-pilot"
    src.mkdir()
    (src / "meta.json").write_text("{}")
    queries = [{"name": n, "description": n, "query": f"Q(X) :- e(X, Y). % {n}",
                "expected": i + 1} for i, n in enumerate(("triangle", "path3", "cycle4", "clique4"))]
    (src / "benchmark.yml").write_text(json.dumps(
        {"name": "snap-com-youtube", "relations": [{"name": "e"}], "queries": queries}))
    written = []
    monkeypatch.setattr(stage, "scale_benches", lambda: [("snapyt", "sw-snap-youtube", src)])
    monkeypatch.setattr(stage, "calib_query", lambda qs, files: {"name": "calib", "query": "c"})
    monkeypatch.setattr(stage, "write_bench", lambda name, rels, qs, *a, **k: written.append((name, qs)))
    monkeypatch.setattr(sys, "argv", ["stage.py", "scale"])
    assert stage.main() == 0
    [(name, qs)] = written
    assert name == "sw-snap-youtube-pre"
    assert [(q["name"], q.get("expected")) for q in qs] == [
        ("calib", None), ("triangle", 1), ("clique4", 4)]


def test_the_paper_config_builds_on_sixteen_threads():
    """The pilot's thread curve (KERMI-1): presized:16 13.6 s, presized:4 on one socket 17.5 s,
    presized:8 across both 20.5 s, so the paper unit builds on 16 threads (placement `all`)."""
    from sweep import PAPER, PAPER_ABLATION, PAPER_BUILD, PAPER_THREADS
    assert PAPER_THREADS == 16
    assert PAPER[:2] == ("pp16", "paper16")
    assert PAPER_BUILD == "--ds-build hash-trie=presized:16"
    assert all(PAPER_BUILD in flags for _, _, flags in (PAPER, *PAPER_ABLATION))


def test_the_paper_guards_read_the_pilots_eight_thread_rows():
    """The pilot ran the paper unit and its ablation on 8 threads (`paper8*` guards); the tier
    gate's estimate reads those rows for the 16-thread guards (sweep.PILOT_ARMS), an
    overestimate, since 16 threads built faster."""
    from sweep import PAPER, PAPER_ABLATION, PILOT_ARMS
    assert {guard: PILOT_ARMS[("hash", guard)] for _, guard, _ in (PAPER, *PAPER_ABLATION)} == {
        "paper16": "paper8", "paper16-le": "paper8-le", "paper16-le-sp": "paper8-le-sp"}


def test_every_uv_and_cargo_call_keeps_its_cache_in_the_run_dir():
    """uv's and cargo's caches live in the run dir, not the node's home (KERMI-1): lib.sh (the
    sweep's scripts) and gen_scale.sh export UV_CACHE_DIR; build.sh exports CARGO_HOME before
    it builds, seeded from ~/.cargo's registry and git checkouts until it is marked seeded."""
    for script in ("lib.sh", "gen_scale.sh"):
        assert 'export UV_CACHE_DIR="$W/cache/uv"' in (SCRIPTS / script).read_text(), script
    build = (SCRIPTS / "build.sh").read_text()
    export = build.index('export CARGO_HOME="$W/cache/cargo"')
    assert export < build.index("cargo build")
    assert 'for d in registry git' in build and '"$HOME/.cargo/$d"' in build


def test_build_completes_a_cargo_home_seed_that_failed_partway(tmp_path):
    """build.sh marks CARGO_HOME seeded only once every copy has finished, so a copy that
    failed partway is completed on the next run instead of kept; ~/.cargo is only read.
    build.sh then refuses on its own checks (no src/ archive here), so nothing builds."""
    import os
    import shutil
    import subprocess
    w = tmp_path / "run"
    (w / "scripts").mkdir(parents=True)
    shutil.copy(SCRIPTS / "build.sh", w / "scripts" / "build.sh")
    (w / "COMMIT").write_text("0" * 40 + "\n")
    registry = tmp_path / "home" / ".cargo" / "registry"
    registry.mkdir(parents=True)
    (registry / "readable").write_text("a")
    unreadable = registry / "unreadable"
    unreadable.write_text("b")
    env = {**os.environ, "HOME": str(tmp_path / "home")}

    def build():
        return subprocess.run(["bash", str(w / "scripts" / "build.sh")], env=env,
                              capture_output=True, text=True)

    unreadable.chmod(0)
    try:
        first = build()
    finally:
        unreadable.chmod(0o644)
    assert first.returncode != 0 and "seeding CARGO_HOME from ~/.cargo/registry failed" in first.stdout
    seeded = w / "cache" / "cargo" / "registry"
    assert not (seeded / "unreadable").exists()
    second = build()
    assert (seeded / "unreadable").exists(), second.stdout
    assert (seeded / "unreadable").read_text() == "b" and (seeded / "readable").read_text() == "a"
    assert sorted(p.name for p in registry.iterdir()) == ["readable", "unreadable"]
    assert "refusing" in second.stdout  # stopped before any cargo build


def test_peak_rss_is_mib_and_its_readers_say_so(tmp_path):
    """KERMI-6: `max_rss_mb` (probe rows, measure.py's MEASURE line) is `ru_maxrss` / 1024, and
    Linux gives `ru_maxrss` in KiB, so the value is MiB; the key keeps its name. probe.py's row
    schema says so, and check_scale.py (like over_limit.py, test_over_limit) turns it into GiB."""
    import os
    import subprocess
    from types import SimpleNamespace

    import probe
    assert probe.rss_mib(SimpleNamespace(ru_maxrss=3 * 1024 * 1024)) == 3072.0  # 3 GiB in KiB
    assert probe.rss_mib(SimpleNamespace(ru_maxrss=1536)) == 1.5
    assert "max_rss_mb" in probe.__doc__ and "MiB" in probe.__doc__
    (tmp_path / "prescreen").mkdir()
    (tmp_path / "prescreen/scale.jsonl").write_text(json.dumps(
        {"bench": "sw-x-pre", "cell": "tree", "query": "q1", "status": "verified", "build_s": 1.0,
         "count_s": 1.0, "answer_rows": 1, "max_rss_mb": 2048.0}) + "\n")
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/gen_scale.out").write_text("MEASURE gen-x rc=0 wall_s=60.0 max_rss_mb=5120\n")
    out = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve().parents[1] / "check_scale.py")],
                         env={**os.environ, "SWEEP_RUN": str(tmp_path)}, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "gen-x: rc 0, 1.0 min, 5.0 GiB" in out.stdout and "peak 2.0 GiB" in out.stdout
