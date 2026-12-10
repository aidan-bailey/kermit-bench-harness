"""Writes the sweep's derived benchmarks into cache/kermit/benchmarks/ (XDG_CACHE_HOME=cache).

    python3 -I stage.py pre      # <name>-pre: calib + every query, for the prescreen
    python3 -I stage.py scale    # the pilot's scale-up candidates (sweep.SCALE) that
                                 # gen_scale.sh generated: <name>-pre, as above
    python3 -I stage.py final    # <name>-<opt>: the Criterion set under that optimiser;
                                 # <name>-<opt>-side: calib + its side set;
                                 # <name>-cb-index[-side]: the index cell's own sets;
                                 # <name>-cb-{duckdb,nemo}[-side]: the engines'

Each derived benchmark is cache-only (no workspace YAML of that name), so `materialize`
serves it as static: its meta.json is a sweep marker, not a generator header, and the
spec-hash and outdated checks do not apply. Its parquet files are hard links into the
source cache (copies when the source is on another filesystem: ~/.cache is), and its
relation list is the source's, with `file://` URLs rewritten to the derived directory
(`ensure_cached` uses a file already at the cache path as is). Nothing is written outside
this run's cache/.

Sources (sweep.py WORKLOADS):
- `sw-wd`: the first instantiation of each of the 124 templates of watdiv-stress-100-test-1,
  rebuilt as the 2026-10-07 sweep's make_sample.py did. The query text and the relation
  list (61) come from the sweep commit's committed YAML (src/, a git archive of COMMIT; the
  YAML is unchanged since b9d1d6e, and the assertions below check it). The parquet files
  are the prelim cache's 61, and the counts are the 2026-10-02 DuckDB ground truth
  (groundtruth/).
- `sw-ox-*` (Oxford DSI, the user, 2026-11-05): the query text and relation list come from
  the sweep commit's committed YAML (`oxford-{uniform,zipf}-s{1..6}`, whose URLs are ZivaHub
  placeholders), the parquet files from oxford_prepare.py's deduplicated copies (oxford/),
  and `expected` from its DuckDB set counts (groundtruth/oxford.json). Every source file in
  ~/.cache and every copy in oxford/ must match its recorded sha256.
- `sw-rmat-*` (R-MAT, the user, 2026-11-12): like every other workload below, from the
  `bench gen rmat` caches in sources/rmat/ (the nine committed grid YAMLs' specs).
- `sw-rmat-24-*` (scale mode): the generated relation with one scan query in place of the
  generated `triangle` (rmat24_source).
- Every other workload: its generator cache's benchmark.yml (queries and `expected`) and
  parquet files. They were generated at meta schema 4, by the smoke run at 2607a04 and by
  #97's acceptance cache. The order check and the efficiency A/B read them with the v6
  binary, through the 2026-10-24 sweep's derived copies.

`calib` (prescreen and side variants only) runs first and matches nothing: one atom over
the smallest relation of arity >= 2 that the queries read, first column bound to a constant
beyond every dictionary. Its interval absorbs process start, load and planning, so each
later query's interval is its describe step: one build and one count (`bench probe`).
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yaml  # noqa: E402

from sweep import (BENCH_DIR, CALIB, INDEX, NOWHERE, OPTS, OXFORD_DIR,  # noqa: E402
                   OXFORD_TRUTH, RMAT24_ROWS, RUN, WATDIV_PRELIM, WATDIV_UPSTREAM, WD1000_OUT,
                   YOUTUBE_QUERIES, all_benches, opt_bench, scale_benches)

ATOM = re.compile(r"([A-Za-z][A-Za-z0-9_]*)\(([^)]*)\)")
PRELIM_EXCLUDED = (
    "q0005,q0008,q0010,q0017,q0020,q0030,q0035,q0079,q0085,q0264,q0306,q0409,q0034,"
    "q0073,q0440,q0018,q0219"
).split(",")
VAR = re.compile(r"\b(V_[A-Za-z0-9_]+|V[0-9]+|[A-Z][A-Za-z0-9_]*)\b(?=\s*[,)])")


def normalise(query: str) -> str:
    """Rename variables to first-appearance order (head name and constants are kept)."""
    head, body = query.split(":-", 1)
    head_args = head[head.index("("):]
    names: dict[str, str] = {}

    def rename(m: re.Match) -> str:
        return names.setdefault(m.group(1), f"X{len(names)}")

    return VAR.sub(rename, head_args) + ":-" + VAR.sub(rename, " ".join(body.split()))


def watdiv_source() -> tuple[list[dict], list[dict], Path]:
    prelim = yaml.safe_load((WATDIV_PRELIM / "benchmark.yml").read_text())
    prelim_q = {q["name"]: q for q in prelim["queries"]}
    names = sorted(set(prelim_q) | set(PRELIM_EXCLUDED))
    assert len(names) == 124, len(names)
    committed = yaml.safe_load((RUN / "src/benchmarks/watdiv-stress-100-test-1.yml").read_text())
    by_name = {q["name"]: q for q in committed["queries"]}
    missing = [n for n in names if n not in by_name]
    assert not missing, f"not in the committed YAML: {missing}"
    for n, q in prelim_q.items():
        a, b = normalise(q["query"]), normalise(by_name[n]["query"])
        assert a == b, f"{n} differs:\n  prelim    {a}\n  committed {b}"
    truth: dict[str, int] = {}
    for f in sorted((RUN / "groundtruth").glob("duckdb-*.json")):
        for n, r in json.loads(f.read_text()).items():
            assert r["status"] == "ok", (f, n, r)
            truth[n] = r["count"]
    absent = [n for n in names if n not in truth]
    assert not absent, f"no ground truth: {absent}"
    relations = [{"name": r["name"]} for r in committed["relations"]]
    queries = [{"name": n, "description": by_name[n]["description"],
                "query": by_name[n]["query"], "expected": truth[n]} for n in names]
    return relations, queries, WATDIV_PRELIM


def generator_source(src: Path) -> tuple[list[dict], list[dict], Path]:
    d = yaml.safe_load((src / "benchmark.yml").read_text())
    for q in d["queries"]:
        assert q.get("expected") is not None, (src, q["name"], "no expected count")
    relations = [{"name": r["name"]} for r in d["relations"]]
    queries = [{k: q[k] for k in ("name", "description", "query", "expected") if k in q}
               for q in d["queries"]]
    return relations, queries, src


def oxford_source(name: str, src: Path) -> tuple[list[dict], list[dict], Path]:
    t = json.loads(OXFORD_TRUTH.read_text())[name]
    assert src == OXFORD_DIR / t["source"], (name, src)
    # The pilot checks the deduplicated copies only: the ~/.cache originals they were made
    # from stay on the dev host (the prepared sweep checked both).
    for r, v in t["relations"].items():
        path = src / f"{r}.parquet"
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        assert got == v["sha256"], f"{path}: sha256 {got} is not the recorded {v['sha256']} ({OXFORD_TRUTH})"
    committed = yaml.safe_load((RUN / "src/benchmarks" / f"{t['source']}.yml").read_text())
    relations = [{"name": r["name"]} for r in committed["relations"]]
    assert [r["name"] for r in relations] == list(t["relations"]), name
    queries = [{"name": q["name"], "description": q["description"], "query": q["query"],
                "expected": t["queries"][q["name"]]["set"]} for q in committed["queries"]]
    return relations, queries, src


# The template mask and body-atom pattern of src/scripts/watdiv_stress_sample.py, which drew
# the scale-100 sample (sw-wd's source) the same way.
ENTITY_CONSTANT = re.compile(r"<http://db\.uwaterloo\.ca/~galuc/wsdbm/[A-Za-z]+[0-9]+>")
BODY_ATOM = re.compile(r"([a-z_0-9]+)\(")


def wd1000_source() -> tuple[list[dict], list[dict], Path]:
    """The first instantiation of each template of WatDiv's stress-1000 test.1 workload, over
    upstream watdiv.100M (scale 1000), as watdiv_stress_sample.py drew sw-wd's at scale 100.
    The YAML is the preprocessor's (gen_scale.sh), not the committed snapshot, which was
    preprocessed over watdiv.10M. No `expected`: the scale probes compare the cells' counts
    with DuckDB's instead."""
    d = yaml.safe_load((WD1000_OUT / "watdiv-stress-1000-test-1.yml").read_text())
    queries = d["queries"]
    lines = [l for l in (WATDIV_UPSTREAM / "watdiv-stress-1000/test.1.sparql").read_text().splitlines()
             if l.strip()]
    assert len(lines) == len(queries), (len(lines), len(queries))
    first: dict[str, int] = {}
    for i, line in enumerate(lines):
        first.setdefault(ENTITY_CONSTANT.sub("<C>", line), i)
    picked = [queries[i] for i in sorted(first.values())]
    for i, q in zip(sorted(first.values()), picked):
        assert q["name"] == f"q{i:04d}", (i, q["name"])
    used = set().union(*(set(BODY_ATOM.findall(q["query"].split(":-", 1)[1])) for q in picked))
    relations = [{"name": r["name"]} for r in d["relations"] if r["name"] in used]
    out = [{k: q[k] for k in ("name", "description", "query") if k in q} for q in picked]
    print(f"sw-wd1000: {len(first)} templates", file=sys.stderr)
    return relations, out, WD1000_OUT


def rmat24_source(src: Path) -> tuple[list[dict], list[dict], Path]:
    """An R-MAT scale-24 candidate (sweep.SCALE): its one relation, `edge`, and one scan query
    instead of the generated `triangle`. The scan builds the same single `edge` index the
    triangle builds (its three atoms share one index spec), so the probe records the build,
    the space and the peak RSS at scale 24 without a join that would run for hours. Its count
    is every row, both directions of every distinct edge, which is exact."""
    d = yaml.safe_load((src / "benchmark.yml").read_text())
    assert [r["name"] for r in d["relations"]] == ["edge"], (src, d["relations"])
    scan = {"name": "scan", "description": "every edge row: the edge index's build and space",
            "query": "Q(X, Y) :- edge(X, Y).", "expected": RMAT24_ROWS}
    return [{"name": "edge"}], [scan], src


def calib_query(queries: list[dict], src: Path) -> dict:
    best = None
    for q in queries:
        for rel, args in ATOM.findall(q["query"].split(":-", 1)[1]):
            k = len([a for a in args.split(",") if a.strip()])
            if k < 2:
                continue
            size = (src / f"{rel}.parquet").stat().st_size
            if best is None or size < best[0]:
                best = (size, rel, k)
    assert best, f"{src}: no relation of arity >= 2"
    _, rel, k = best
    rest = ", ".join(f"Y{i}" for i in range(1, k))
    return {"name": CALIB, "description": "load baseline, matches nothing",
            "query": f"Q(Y1) :- {rel}({NOWHERE}, {rest}).", "expected": 0}


def link_or_copy(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        shutil.copy2(src, dst)


def write_bench(name: str, relations: list[dict], queries: list[dict], src: Path,
                description: str, extra_meta: dict) -> None:
    out = BENCH_DIR / name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for r in relations:
        p = src / f"{r['name']}.parquet"
        assert p.exists(), f"no parquet file: {p}"
        link_or_copy(p, out / p.name)
    bench = {
        "name": name,
        "description": description,
        "relations": [{"name": r["name"], "url": f"file://{out}/{r['name']}.parquet"}
                      for r in relations],
        "queries": queries,
    }
    (out / "benchmark.yml").write_text(yaml.safe_dump(bench, sort_keys=False, width=100,
                                                      allow_unicode=True))
    meta = {"kind": "kermit-sweep-sample", "source": str(src),
            "built_by": f"{RUN.name}/scripts/stage.py", **extra_meta}
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"{name}: {len(queries)} queries, {len(relations)} relations", file=sys.stderr)


def main() -> int:
    mode = sys.argv[1]
    if mode == "scale":
        for tag, name, src in scale_benches():
            ready = (WD1000_OUT / "watdiv-stress-1000-test-1.yml").exists() if src is None \
                else (src / "meta.json").exists()  # bench gen writes meta.json last
            if not ready:
                print(f"{name}: not generated, skipped", file=sys.stderr)
                continue
            relations, queries, files = (wd1000_source() if src is None
                                         else rmat24_source(src) if tag.startswith("rmat24")
                                         else generator_source(src))
            if tag == "snapyt":  # sweep.YOUTUBE_QUERIES: path3 and cycle4 only time out at scale
                queries = [q for q in queries if q["name"] in YOUTUBE_QUERIES]
                assert sorted(q["name"] for q in queries) == sorted(YOUTUBE_QUERIES), (name, queries)
            write_bench(f"{name}-pre", relations, [calib_query(queries, files)] + queries, files,
                        f"pilot scale probe: {files.name} ({tag})", {"variant": "pre", "scale": tag})
        return 0
    sets = json.loads((RUN / "queries.json").read_text()) if mode == "final" else None
    for tag, name, src in all_benches():
        relations, queries, files = (watdiv_source() if src is None
                                     else oxford_source(name, src) if tag == "ox"
                                     else generator_source(src))
        what = ("124 WatDiv stress-100 test-1 templates, first instantiation" if src is None
                else f"{src.name}, deduplicated ({tag})" if tag == "ox"
                else f"{src.name} ({tag})")
        calib = calib_query(queries, files)
        if mode == "pre":
            write_bench(f"{name}-pre", relations, [calib] + queries, files,
                        f"prescreen: {what}", {"variant": "pre"})
            continue
        b = sets[tag]["benches"][name]
        for opt in OPTS:  # per-optimiser sets (select_queries.py, amendment 2)
            s = b["by_opt"][opt]
            crit = [q for q in queries if q["name"] in s["criterion"]]
            side = [q for q in queries if q["name"] in s["side"]]
            cb, sb = opt_bench(name, opt), opt_bench(name, opt, side=True)
            for d in (BENCH_DIR / cb, BENCH_DIR / sb):
                if d.exists():
                    shutil.rmtree(d)
            if crit:
                write_bench(cb, relations, crit, files, f"Criterion set under {opt}: {what}",
                            {"variant": "criterion", "optimiser": opt, "cells": b["cells"],
                             "excluded": s["excluded"], "side": s["side"]})
            if side:
                write_bench(sb, relations, [calib] + side, files, f"side set under {opt}: {what}",
                            {"variant": "side", "optimiser": opt, "cells": b["cells"]})
        # The own sets of the index cell and the engines (select_queries.py), cost-based only.
        for cell, ix in [(INDEX, b["index"]), *b["engines"].items()]:
            crit = [q for q in queries if q["name"] in ix["criterion"]]
            side = [q for q in queries if q["name"] in ix["side"]]
            cb, sb = opt_bench(name, "cost-based", cell=cell), opt_bench(name, "cost-based", side=True, cell=cell)
            for d in (BENCH_DIR / cb, BENCH_DIR / sb):
                if d.exists():
                    shutil.rmtree(d)
            if crit:
                write_bench(cb, relations, crit, files, f"{cell} cell's Criterion set under cost-based: {what}",
                            {"variant": "criterion", "optimiser": "cost-based", "cells": [cell],
                             "excluded": ix["excluded"], "side": ix["side"]})
            if side:
                write_bench(sb, relations, [calib] + side, files, f"{cell} cell's side set under cost-based: {what}",
                            {"variant": "side", "optimiser": "cost-based", "cells": [cell]})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
