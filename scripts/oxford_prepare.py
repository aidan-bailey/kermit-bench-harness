"""Prepares the Oxford workload (the user, 2026-11-05: "include Oxford, from the local cache").
Run once, before the chain; its outputs are inputs of the sweep, like groundtruth/.

    direnv exec <kermit checkout> uv run -q --with pyyaml python -I scripts/oxford_prepare.py

The 12 Oxford DSI benchmarks (`oxford-{uniform,zipf}-s{1..6}`) are read from
~/.cache/kermit/benchmarks/ (read only), since their committed YAMLs carry ZivaHub
placeholder URLs and cannot be fetched. 87 of their 96 relation files hold duplicate rows
(zipf `P` about 55 %). The sorted tries store sets and drop them, while HashTrie and
HashIndex keep them (`KEEPS_DUPLICATES`), so on the raw files the two families compute
different answers: no single `expected` could verify both, and their timings would compare
different work. The sweep therefore reads deduplicated copies, as H2O and JOB are built
duplicate-free so that sets and multisets agree:

- oxford/<benchmark>/<R>.parquet: each relation's distinct rows, the first occurrence of
  each in file order (so the input order a HashTrie build sees is the source's), as `Int64`
  columns named as in the source.
- groundtruth/oxford.json, per benchmark: each relation's source and output sha256, rows and
  distinct rows; each query's count on the deduplicated files (`set`, the sweep's
  `expected`) and on the raw files (`bag`, what the hash cells count there), both from an
  aggregated formula (a sum of products of per-key multiplicities), and a naive
  `COUNT(*)` of the join on the deduplicated files (`naive_set`) when the set count is at
  most NAIVE_MAX, which must equal `set`.

stage.py checks the source digests against ~/.cache before staging, and the output digests
against oxford/, so a changed cache or a changed copy stops the chain.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yaml  # noqa: E402

from sweep import OXFORD_BENCHES, OXFORD_DIR, OXFORD_TRUTH, RUN  # noqa: E402

# Dev host only: it made oxford/ (2026-11-05), which the pilot ships; the node never runs it.
HOME_CACHE = Path.home() / ".cache/kermit/benchmarks"

DUCKDB = os.environ.get("DUCKDB") or shutil.which("duckdb")
NAIVE_MAX = 10**8  # a naive count enumerates every row of the join
THREADS = 4  # a shared host
# Each relation's columns, by position: kermit binds an atom's terms positionally.
COLUMNS = {"P": "a", "Q": "a", "R": "a, b, x", "S": "a, c, y", "T": "b, c, z",
           "U": "x, d", "V": "y, e", "W": "z, f"}
# The committed queries, which the counts below are written for. A changed YAML stops here.
QUERIES = {
    "binary-join": "Result(A) :- P(A), Q(A).",
    "triangle": "Result(A, B, C) :- R(A, B, X), S(A, C, Y), T(B, C, Z).",
    "six-way": "Result(A, B, C, X, Y, Z) :- R(A, B, X), S(A, C, Y), T(B, C, Z), U(X, D), "
               "V(Y, E), W(Z, F).",
}


def rel(d: Path, r: str, cols: str | None = None) -> str:
    return f"read_parquet('{d / f'{r}.parquet'}') AS {r.lower()}({cols or COLUMNS[r]})"


def grouped(d: Path, r: str, keys: str) -> str:
    """`r`'s rows counted per value of `keys` (multiplicities, on raw files)."""
    return f"(SELECT {keys}, count(*)::HUGEINT AS n FROM {rel(d, r)} GROUP BY {keys})"


def formula(q: str, d: Path) -> str:
    """The number of full assignments of `q` over the files in `d`, with each row counted
    as often as it occurs: a sum over the join keys of the product of multiplicities. The
    payload variables (X, Y, Z in `triangle`; D, E, F in `six-way`) are summed out first."""
    if q == "binary-join":
        return (f"SELECT sum(p.n * q.n) FROM {grouped(d, 'P', 'a')} p "
                f"JOIN {grouped(d, 'Q', 'a')} q ON p.a = q.a")
    if q == "triangle":
        return (f"SELECT sum(r.n * s.n * t.n) FROM {grouped(d, 'R', 'a, b')} r "
                f"JOIN {grouped(d, 'S', 'a, c')} s ON s.a = r.a "
                f"JOIN {grouped(d, 'T', 'b, c')} t ON t.b = r.b AND t.c = s.c")
    return (f"SELECT sum(r.n * s.n * t.n * u.n * v.n * w.n) FROM {grouped(d, 'R', 'a, b, x')} r "
            f"JOIN {grouped(d, 'S', 'a, c, y')} s ON s.a = r.a "
            f"JOIN {grouped(d, 'T', 'b, c, z')} t ON t.b = r.b AND t.c = s.c "
            f"JOIN {grouped(d, 'U', 'x')} u ON u.x = r.x "
            f"JOIN {grouped(d, 'V', 'y')} v ON v.y = s.y "
            f"JOIN {grouped(d, 'W', 'z')} w ON w.z = t.z")


def naive(q: str, d: Path) -> str:
    """The same count by enumerating the join, with column names apart per relation."""
    if q == "binary-join":
        return (f"SELECT count(*) FROM {rel(d, 'P', 'pa')} JOIN {rel(d, 'Q', 'qa')} ON pa = qa")
    tri = (f"FROM {rel(d, 'R', 'ra, rb, rx')} JOIN {rel(d, 'S', 'sa, sc, sy')} ON sa = ra "
           f"JOIN {rel(d, 'T', 'tb, tc, tz')} ON tb = rb AND tc = sc")
    if q == "triangle":
        return f"SELECT count(*) {tri}"
    return (f"SELECT count(*) {tri} JOIN {rel(d, 'U', 'ux, ud')} ON ux = rx "
            f"JOIN {rel(d, 'V', 'vy, ve')} ON vy = sy JOIN {rel(d, 'W', 'wz, wf')} ON wz = tz")


def duck(sql: str) -> list[str]:
    out = subprocess.run([DUCKDB, "-csv", "-noheader", "-c", f"SET threads = {THREADS};",
                          "-c", sql], check=True, capture_output=True, text=True).stdout
    return [field for line in out.split() for field in line.split(",")]  # rows, then columns


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    assert DUCKDB, "no duckdb: run in the dev shell (direnv exec) or set DUCKDB"
    version = subprocess.run([DUCKDB, "--version"], check=True, capture_output=True,
                             text=True).stdout.strip()
    truth: dict = {"_meta": {"duckdb": version, "source": str(HOME_CACHE),
                             "built_by": f"{RUN.name}/scripts/oxford_prepare.py",
                             "naive_max": NAIVE_MAX}}
    for name, src_name in OXFORD_BENCHES:
        committed = yaml.safe_load((RUN / "src/benchmarks" / f"{src_name}.yml").read_text())
        assert [r["name"] for r in committed["relations"]] == list(COLUMNS), src_name
        got = {q["name"]: " ".join(q["query"].split()) for q in committed["queries"]}
        assert got == QUERIES, f"{src_name}: the committed queries changed: {got}"
        src, out = HOME_CACHE / src_name, OXFORD_DIR / src_name
        out.mkdir(parents=True, exist_ok=True)
        rels = {}
        for r, cols in COLUMNS.items():
            s, o = src / f"{r}.parquet", out / f"{r}.parquet"
            names = duck(f"SELECT name FROM parquet_schema('{s}') WHERE num_children IS NULL")
            assert names == [c.strip().upper() for c in cols.split(",")], (s, names)
            keep = ", ".join(names)
            o.unlink(missing_ok=True)
            duck(f"COPY (SELECT {keep} FROM (SELECT *, row_number() OVER (PARTITION BY {keep} "
                 f"ORDER BY file_row_number) AS k FROM read_parquet('{s}', file_row_number = true)) "
                 f"WHERE k = 1 ORDER BY file_row_number) TO '{o}' (FORMAT parquet)")
            rows, distinct = map(int, duck(f"SELECT count(*), (SELECT count(*) FROM (SELECT DISTINCT * "
                                           f"FROM '{s}')) FROM '{s}'"))
            written, wdistinct = map(int, duck(f"SELECT count(*), (SELECT count(*) FROM (SELECT DISTINCT * "
                                               f"FROM '{o}')) FROM '{o}'"))
            assert written == wdistinct == distinct, (o, written, wdistinct, distinct)
            types = duck(f"SELECT type FROM parquet_schema('{o}') WHERE num_children IS NULL")
            assert set(types) == {"INT64"}, (o, types)
            rels[r] = {"source_sha256": sha(s), "sha256": sha(o), "rows": rows, "distinct": distinct}
        queries = {}
        for q in QUERIES:
            [set_n], [bag_n] = duck(formula(q, out)), duck(formula(q, src))
            queries[q] = {"set": int(set_n), "bag": int(bag_n), "naive_set": None}
            if int(set_n) <= NAIVE_MAX:
                [n] = duck(naive(q, out))
                assert int(n) == int(set_n), (name, q, "naive", n, "formula", set_n)
                queries[q]["naive_set"] = int(n)
        truth[name] = {"source": src_name, "relations": rels, "queries": queries}
        print(f"{name}: " + ", ".join(f"{q} set {v['set']} bag {v['bag']} ({v['bag'] / max(v['set'], 1):.2f}x)"
                                      + ("" if v["naive_set"] is not None else ", no naive")
                                      for q, v in queries.items()), file=sys.stderr)
    OXFORD_TRUTH.parent.mkdir(parents=True, exist_ok=True)
    OXFORD_TRUTH.write_text(json.dumps(truth, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
