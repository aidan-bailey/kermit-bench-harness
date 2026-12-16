"""over_limit.py and over_limit.sh: the over-limit re-run (KERMI-3, 2026-12-16)."""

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
