"""over_limit.py and over_limit.sh: the over-limit re-run (KERMI-3, 2026-12-16)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import yaml  # noqa: E402

SCRIPTS = Path(__file__).resolve().parents[1]
G500 = 4_989_402_276  # graph500-s12 path3's answers: over a Tuples batch's 2^32 - 1 rows


def fake_source(run: Path, queries) -> None:
    """A source run's <name>-pre benchmarks: calib, another query and the re-run's query."""
    for name, query in queries:
        d = run / "cache/kermit/benchmarks" / f"{name}-pre"
        d.mkdir(parents=True)
        (d / "edge.parquet").write_bytes(b"x")
        rows = G500 if name == "sw-rmat-graph500-s12" else 2_000_000_000
        (d / "benchmark.yml").write_text(yaml.safe_dump({
            "name": f"{name}-pre",
            "relations": [{"name": "edge", "url": f"file://{d}/edge.parquet"}],
            "queries": [{"name": "calib", "query": "Q(Y) :- edge(c9, Y).", "expected": 0},
                        {"name": "other", "query": "Q(X) :- edge(X, Y).", "expected": 1},
                        {"name": query, "query": "Q(X) :- edge(X, Y).", "expected": rows}]}))


def test_stage_keeps_calib_and_the_query_and_links_the_relations(monkeypatch, tmp_path):
    import over_limit
    import stage
    src, out = tmp_path / "thesis", tmp_path / "ol/cache/kermit/benchmarks"
    fake_source(src, over_limit.QUERIES)
    monkeypatch.setattr(stage, "BENCH_DIR", out)
    over_limit.stage(src)
    for name, query in over_limit.QUERIES:
        b = out / f"{name}-ol"
        d = yaml.safe_load((b / "benchmark.yml").read_text())
        assert [q["name"] for q in d["queries"]] == ["calib", query]
        assert d["relations"] == [{"name": "edge", "url": f"file://{b}/edge.parquet"}]
        pre = src / "cache/kermit/benchmarks" / f"{name}-pre/edge.parquet"
        assert (b / "edge.parquet").stat().st_ino == pre.stat().st_ino  # a hard link


def test_steps_run_nemo_first_and_skip_what_a_batch_cannot_hold(monkeypatch, tmp_path):
    import over_limit
    import stage
    src, out = tmp_path / "thesis", tmp_path / "ol/cache/kermit/benchmarks"
    fake_source(src, over_limit.QUERIES)
    monkeypatch.setattr(stage, "BENCH_DIR", out)
    monkeypatch.setattr(over_limit, "BENCH_DIR", out)
    over_limit.stage(src)
    steps = over_limit.steps()
    assert steps[:4] == [(f"{n}-ol", "nemo", "default", "--materialize") for n, _ in over_limit.QUERIES]
    rest = steps[4:]
    assert len(rest) == 4 * len(over_limit.QUERIES)
    skipped = [s for s in rest if s[2] == "SKIP"]
    assert [s[:2] for s in skipped] == [("sw-rmat-graph500-s12-ol", c) for c in over_limit.KERMIT_CELLS]
    assert all(str(G500) in s[3] for s in skipped)
    assert all(s[2:] == ("mat", "--materialize") for s in rest if s[2] != "SKIP")


def test_the_limit_holds_every_answer_and_the_script_passes_it():
    import over_limit
    from sweep import MATERIALIZE_MAX_BYTES
    assert over_limit.OVER_LIMIT_BYTES >= 166_766_940_320 > MATERIALIZE_MAX_BYTES  # q0005's answer
    sh = (SCRIPTS / "over_limit.sh").read_text()
    assert '--materialize-max-bytes "$MAT_MAX"' in sh and "over_limit.py limit" in sh
    assert "pin.sh preferred $PY scripts/probe.py" in sh
    assert "CHAIN_EXIT=" in sh  # host_sampler.py stops on it


def probe_row(bench, query, cell, label, status="verified", mat=10.0, rss_mb=2048.0):
    return {"label": label, "bench": bench, "cell": cell, "optimiser": "cost-based",
            "arm": "default" if cell == "nemo" else "mat", "query": query, "status": status,
            "count_s": 1.0, "materialize_s": mat, "answer_rows": 7, "max_rss_mb": rss_mb}


def fake_rerun(run: Path) -> None:
    """A re-run dir: calib rows, a contended first attempt redone, a row of another label,
    and over_limit.sh's SKIP line for a cell the batch limit rules out."""
    rows = [probe_row("sw-wd-ol", "calib", "nemo", "ol-a1"),
            probe_row("sw-wd-ol", "q0005", "nemo", "ol-a1", mat=3.0),
            probe_row("sw-wd-ol", "q0005", "tree", "ol-a1", mat=99.0),
            probe_row("sw-wd-ol", "q0005", "tree", "ol-a2", mat=9.0, rss_mb=3 * 1024),
            probe_row("sw-wd-ol", "q0005", "hash", "side-r1-a1", mat=1.0),
            probe_row("sw-rmat-graph500-s12-ol", "path3", "nemo", "ol-a1")]
    (run / "side").mkdir(parents=True)
    (run / "side/probe.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (run / "logs").mkdir()
    (run / "logs/chain.log").write_text(
        "RUN sw-wd-ol-tree 2026-12-16T15:23:33+01:00 load 0.87 busy 0.02 attempt 1\n"
        f"SKIP sw-rmat-graph500-s12-ol tree: path3: {G500} answers, over a Tuples batch's "
        "4294967295 rows\nCHAIN_EXIT=0 2026-12-16T16:47:34+01:00\n")


def test_results_keep_the_latest_attempt_and_the_skips(tmp_path):
    import over_limit
    fake_rerun(tmp_path)
    res = over_limit.results(tmp_path)
    assert sorted(res) == [("sw-rmat-graph500-s12", "path3"), ("sw-wd", "q0005")]
    wd = res[("sw-wd", "q0005")]
    assert sorted(wd) == ["nemo", "tree"]  # no calib, no row of another label
    assert (wd["tree"]["label"], wd["tree"]["materialize_s"]) == ("ol-a2", 9.0)
    g500 = res[("sw-rmat-graph500-s12", "path3")]
    assert g500["tree"] == {"status": "skipped",
                            "reason": f"{G500} answers, over a Tuples batch's 4294967295 rows"}
    assert over_limit.results(tmp_path / "missing") == {}


def test_table_puts_nemo_first_in_gib_and_names_every_cell(tmp_path):
    import over_limit
    fake_rerun(tmp_path)
    lines = over_limit.table(over_limit.results(tmp_path))
    g = lines.index("  rmat-graph500-s12/path3: 7 answers")
    w = lines.index("  wd/q0005: 7 answers")
    assert [l.split()[0] for l in lines[w + 1:w + 6]] == ["nemo", "tree", "column", "hash", "index"]
    assert "materialize      9.0 s" in lines[w + 2] and "peak    3.0 GiB" in lines[w + 2]
    assert lines[w + 3] == "    column  not run"
    assert lines[g + 2] == f"    tree    skipped: {G500} answers, over a Tuples batch's 4294967295 rows"


def test_imports_without_pyyaml(monkeypatch):
    """analyse.py imports over_limit on a python3 without PyYAML."""
    import importlib
    monkeypatch.setitem(sys.modules, "yaml", None)  # `import yaml` raises ImportError
    for mod in ("over_limit", "stage"):
        monkeypatch.delitem(sys.modules, mod, raising=False)
    assert hasattr(importlib.import_module("over_limit"), "results")
