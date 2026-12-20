"""Shared definitions of the next full sweep. The other scripts import it and add this
directory to sys.path themselves, since `python3 -I` leaves it out.

The harness is the 2026-10-24 sweep's, adapted on 2026-10-27 for report schema v6 (the
measure layer and `bench probe`), on 2026-11-02 for v7, on 2026-11-03 for v8 and on
2026-12-20 for v9 (`SCHEMA`; the second thesis sweep, KERMI-19); README.md lists the changes.
The design is the one the user decided for the 2026-10-24 sweep, and it is to be confirmed
at launch:
- workloads C: WatDiv, LUBM, triangle, H2O, SNAP and JOB;
- one optimiser, cost-based (the user, 2026-11-18, for the thesis sweep and this pilot alike;
  it was cost-based and cardinality before, and `cardinality` is dropped from `OPTS`);
- the arms and the hybrid replicates.
On 2026-11-03 the user added the binary hash join as a fourth cell (`INDEX`, below). On
2026-11-05 the user added the Oxford DSI workload (`ox`, below), the thesis's scale and skew
axes, read from deduplicated copies of the local cache (oxford_prepare.py), and the
external engines, DuckDB and Nemo (`ENGINES`, below), with an engine phase that measures
every engine pair directly (RQ1.4). On 2026-11-12 the user added R-MAT (`rmat`, below), the
committed nine-YAML grid, to supersede Oxford as the scale and skew workload, under the
harness's own rule (CRIT_MAX_S, the side sets) with a longer prescreen watchdog
(RMAT_TIMEOUT_S), and scale 24 as three scale-up candidates (SCALE). On 2026-11-17 the user
added the paper unit, the closest-to-paper HashTrie configuration as one arm on every
workload, the paper's ablation on R-MAT, and `end-to-end` on the units with lazy expansion
(`PAPER`, below).

Paths come from this file's location, so the run dir can be renamed before launch.
"""

from __future__ import annotations

import collections
import json
import os
import re
import sys
from pathlib import Path
from typing import NamedTuple

# SWEEP_RUN overrides the run dir for dry runs of the planning scripts (never in the chain).
RUN = Path(os.environ.get("SWEEP_RUN", Path(__file__).resolve().parent.parent))
BENCH_DIR = RUN / "cache/kermit/benchmarks"
# The pilot (2026-11-10) is self-contained, so it can be rsynced to the benchmark node: every
# source dataset is a copy (or hard link) under sources/, taken on 2026-11-10 from the dev
# host's caches the prepared sweep read (SOURCES/README.md lists where each came from).
SOURCES = RUN / "sources"
SMOKE = SOURCES  # was bench-smoke-2026-10-23-2607a04/xdg/kermit/benchmarks
JOB97 = SOURCES / "job"  # was job-97/xdg/kermit/benchmarks
WATDIV_PRELIM = SOURCES / "watdiv-stress-100-test-1-prelim"
# Generated on the node by scripts/gen_scale.sh (the scale-up candidates, SCALE below).
GEN = SOURCES / "gen"
WATDIV_UPSTREAM = SOURCES / "watdiv-upstream"
# PILOT (a marker file in the run dir): the dress rehearsal. One replicate, Criterion at 10
# samples, trimmed query sets (select_queries.py), and the scale and thread phases. The
# thesis sweep's run dir has no marker.
PILOT = (RUN / "PILOT").exists()

# The optimisers every shared cell runs under. `cardinality` was dropped on 2026-11-18 (the user):
# the thesis sweep plans with cost-based only, and since kermit 6359b05a cost-based also gives
# the binary hash join its own join order (`--join-order` follows `--optimiser`). Every
# script reads this list (prescreen.sh through `opts`), so it is the one place to change.
OPTS = ["cost-based"]
OPT_SHORT = {"cost-based": "cb"}
# The shared cells, the three worst-case optimal joins: every query set is taken over them.
CELLS = {"tree": "tree-trie", "column": "column-trie", "hash": "hash-trie"}
# The binary hash join (the user, 2026-11-03: a fourth cell, cost-based only, on every
# workload). It is the baseline for what the shared cells buy, so it must not shape their
# sets: a query it cannot run in time leaves only its own set. Its sets are drawn from the
# shared cost-based sets (select_queries.py), and it runs its own derived benchmarks
# (`opt_bench(..., cell=INDEX)`). Under `ProbeKeys` its `plan` axis is the reordered plan
# V', not the shared cells' variable order, so analyse.py checks its plans apart.
INDEX = "index"
# The external engines (the user, 2026-11-05: option A, every engine pair measured directly).
# Like the index cell they run cost-based only, on sets of their own drawn from the shared
# cost-based sets, so they never shape the shared sets. Each measures the metrics it is
# compared with kermit on (CLAUDE.md, "Compare engines on like-for-like pairs only"):
# DuckDB `end_to_end` (its hash tables are built inside its `iteration`), Nemo `build`,
# `materialize` and `space` (it has no streamed `iteration`). DuckDB runs one thread, the
# parallelism of kermit's joins. Their `plan` axis is the shared cells' prepared plan V
# (Nemo follows it, DuckDB plans its own join order), so analyse.py checks it with V.
# DuckDB also measures `planning` since report v9 (KERMI-19, the user, 2026-12-20): its
# statement is prepared in the untimed load, so `end_to_end + planning` is its query-in,
# answer-out time. Nemo has no planning step of its own.
ENGINES = {"duckdb": "end-to-end planning", "nemo": "build materialize space"}
# Cells with sets of their own, drawn from the shared cost-based sets (`opt_bench(cell=...)`).
OWN_SETS = (INDEX, *ENGINES)
# The engine phase's kermit units (make_plan.py): every kermit cell measures the metrics the
# engines are compared on, once, cost-based. `end-to-end` (a build plus one query) pairs with
# DuckDB's, `materialize` with Nemo's; the latter has a prescreen guard (`materialize`). The
# `e2e` unit measures `planning` beside it (report v9, KERMI-19), so analyse.py can set
# `end_to_end` and `end_to_end + planning` against DuckDB's from one step each.
KERMIT_ENGINE_UNITS = {"e2e": "end-to-end planning", "mat": "materialize"}
# `--materialize-max-bytes` on every `bench probe` and `bench run` (probe.py, run_bench.sh).
# 64 GiB since the pilot's first launch (the user, 2026-12-08): kermit's default of 4 GiB was
# sized for the 30 GiB dev host, and in the pilot's tier-1 prescreen it skipped Nemo on
# eight R-MAT queries whose answers are 4.4-160 GB. 64 GiB admits six of those; a query over
# it still skips `materialize` (no M, no verification), as before.
MATERIALIZE_MAX_BYTES = 64 * 2**30
# The paper unit (the user, 2026-11-17): the closest-to-paper HashTrie configuration
# (docs/data-structures/hash-trie.md, "the presized build") as one arm on the hash cell, on
# every workload, cost-based, in every replicate its workload runs:
# - singleton pruning and lazy child expansion (Freitag et al., TUM-I2082 §3.3.1);
# - trie levels for the join keys only (#116; §3.1);
# - every table sized once at 2^ceil(log2(1.25 |L|)) (Algorithm 2, line 3: root and child
#   capacity `tuples` at load factor 0.8);
# - the presized build: the tuples partitioned on the first join key's hash as they are
#   copied, then the root filled in parallel (§3.3.2; its regions and tail are kermit's).
# The hash stays SipHash, the default. The paper names no hash function (it gives AquaHash
# and MurmurHash as examples of one whose collisions are rare), so the paper unit differs
# from the default by the paper's optimisations alone, and the `fx` arm says what the hash
# costs; HashIndex's SipHash default keeps the index cell on the same hash. The stack is
# the join suite's `HashTrieSipPrunedLazyKeysPaper` (there at presized:2). PAPER_THREADS is
# its build's thread count: 16 for the thesis sweep, every logical CPU of the benchmark node
# (placement `all`), from the pilot's thread curve (KERMI-1, the user, 2026-12-10:
# presized:16 13.6 s, presized:4 on one socket 17.5 s, presized:8 across both 20.5 s); the
# pilot ran 8. Its build is parallel, so its `build` compares with the other parallel builds
# (`p8`, `ps8`), not the serial cells.
PAPER_THREADS = 16
PAPER_SIZING = "--ds-config root-capacity=tuples,child-capacity=tuples,load-factor=0.8"
PAPER_BUILD = f"--ds-build hash-trie=presized:{PAPER_THREADS}"
# (arm, guard, flags): make_plan.py's arm name, prescreen.sh's guard name, and the flags.
PAPER = (f"pp{PAPER_THREADS}", f"paper{PAPER_THREADS}",
         f"--ds-layout-pruning on --ds-layout-expansion lazy --ds-layout-levels keys "
         f"{PAPER_SIZING} {PAPER_BUILD}")
# The paper's ablation (TUM-I2082 §5.4.2, Table 6: from every optimisation on, disable lazy
# child expansion, then singleton pruning as well, then radix partitioning as well), on
# R-MAT, the sweep's random graphs, as two more arms beside the paper unit. Its last step is
# left out: kermit has no unpartitioned parallel build, so turning partitioning off would
# drop the threads too; H2O's `r8` against the default measures partitioning on one thread.
PAPER_ABLATION = [
    (f"pp{PAPER_THREADS}-le", f"paper{PAPER_THREADS}-le",
     f"--ds-layout-pruning on --ds-layout-levels keys {PAPER_SIZING} {PAPER_BUILD}"),
    (f"pp{PAPER_THREADS}-le-sp", f"paper{PAPER_THREADS}-le-sp",
     f"--ds-layout-levels keys {PAPER_SIZING} {PAPER_BUILD}"),
]
# Guards whose arm builds lazily: a lazy HashTrie's `iteration` runs on a fresh build per
# sample (query_seconds' `lazy`). Guards whose arm also measures `end-to-end` (one build and
# one query per sample): lazy expansion moves child building from `build` into `iteration`,
# so only `end_to_end` shows its net, and the ablation's steps compare there too. Their base
# is the engine phase's `e2e` unit (the default Layouts, cost-based, once; analyse.py).
LAZY_GUARDS = {"lazy", PAPER[1]}
E2E_GUARDS = {"lazy", PAPER[1], *(g for _, g, _ in PAPER_ABLATION)}
CELL_ARGS = {
    "tree": ["-i", "tree-trie", "-a", "leapfrog-triejoin"],
    "column": ["-i", "column-trie", "-a", "leapfrog-triejoin"],
    "hash": ["-i", "hash-trie", "-a", "hash-triejoin"],
    INDEX: ["-i", "hash-index", "-a", "binary-hash-join"],
    "duckdb": ["--engine", "duckdb", "--engine-threads", "1"],
    "nemo": ["--engine", "nemo"],
}
# Every HashTrie cell states its trie levels (KERMI-1, the user, 2026-12-10): `keys`, kermit's
# default since then, so that no row depends on kermit's default. An arm's own
# `--ds-layout-levels` replaces it (clap refuses a repeated flag): the `al` arm and the paper
# unit, which states `keys` itself.
HASH_LEVELS = ["--ds-layout-levels", "keys"]


def cell_args(cell: str, flags: list[str]) -> list[str]:
    """The arguments that select `cell` for a step whose arm passes `flags`: CELL_ARGS, plus
    HASH_LEVELS on the hash cell unless the arm states its own levels (`--ds-layout-levels X`
    or `--ds-layout-levels=X`)."""
    levels = HASH_LEVELS[0]
    if cell == "hash" and not any(f == levels or f.startswith(levels + "=") for f in flags):
        return [*CELL_ARGS[cell], *HASH_LEVELS]
    return list(CELL_ARGS[cell])

# Workload tag -> [(derived benchmark name, source cache dir)]. The source dir holds the
# parquet files. For every workload but WatDiv it also holds the benchmark.yml whose
# queries and `expected` counts the derived benchmark copies; WatDiv is built from the
# prelim sample instead (see stage.py).
WORKLOADS: dict[str, list[tuple[str, Path | None]]] = {
    "wd": [("sw-wd", None)],
    "lubm": [("sw-lubm", SOURCES / "lubm-reference")],
    "h2o": [("sw-h2o", SMOKE / "h2o"), ("sw-h2o-sorted", SMOKE / "h2o-sorted")],
    "snap": [("sw-snap-amazon", SMOKE / "snap-com-amazon-smoke-amazon"),
             ("sw-snap-dblp", SMOKE / "snap-com-dblp-smoke-dblp")],
    "job": [(f"sw-job-{n}", JOB97 / f"job-{n}") for n in range(1, 34)],
}
# Oxford DSI (the user, 2026-11-05): uniform and zipf at scales s1-s6 (1K-32K rows per
# relation before deduplication), three query shapes each. The committed YAMLs' ZivaHub URLs
# are placeholders, so the data is the local cache's, deduplicated by oxford_prepare.py into
# OXFORD_DIR (87 of the 96 files hold duplicate rows, which the sorted tries drop and the
# hash cells count). Its counts and every file's digest are in OXFORD_TRUTH.
OXFORD_DIR = RUN / "oxford"
OXFORD_TRUTH = RUN / "groundtruth/oxford.json"
OXFORD_BENCHES = [(f"sw-ox-{d}-s{n}", f"oxford-{d}-s{n}")
                  for d in ("uniform", "zipf") for n in range(1, 7)]
WORKLOADS["ox"] = [(name, OXFORD_DIR / src) for name, src in OXFORD_BENCHES]
# R-MAT (the user, 2026-11-12): the nine committed grid YAMLs (`benchmarks/rmat-*.yml` at
# COMMIT; docs/benchmarks/RMAT.md, "The committed grid"), generated on the dev host by
# `bench gen rmat` with each YAML's flags into sources/rmat/ (`rmat-<scale>-<skew>-s<scale>`;
# each meta.json's spec_hash equals the YAML's pin in kermit-bench/tests/spec_hashes.rs). The
# queries are the YAMLs' subsets, with the count oracle's `expected`. It is the scale and
# skew workload that supersedes Oxford: scales four apart from in-L3 to DRAM, three skews.
RMAT_GRID = [("uniform", 12), ("uniform", 16), ("uniform", 20), ("mild", 12), ("mild", 16),
             ("mild", 20), ("graph500", 12), ("graph500", 14), ("graph500", 16)]
WORKLOADS["rmat"] = [(f"sw-rmat-{skew}-s{n}", SOURCES / "rmat" / f"rmat-{n}-{skew}-s{n}")
                     for skew, n in RMAT_GRID]
# LSQB (the user, 2026-11-18: tier 3): SF 0.1, 1 and 10, queries q1-q4 with LSQB's published
# counts as `expected` (kermit docs/benchmarks/LSQB.md), from `bench gen lsqb` caches in
# sources/lsqb/ generated on the dev host (README, "Tiers"). It runs the four cells and `e2e`
# only (unit_tier); its tries are two levels deep, like R-MAT's.
LSQB_SCALES = ("0.1", "1", "10")
WORKLOADS["lsqb"] = [(f"sw-lsqb-sf{s.replace('.', '')}", SOURCES / "lsqb" / f"lsqb-sf{s}-sweep")
                     for s in LSQB_SCALES]
# R-MAT's prescreen watchdog (prescreen.sh), in place of QUERY_TIMEOUT_S (the user,
# 2026-11-12). The grid keeps `clique4` of rmat-graph500-s14, whose single runs take 131-209 s
# on the dev host (HashTrie slowest), so 1.5-2x slower Broadwell cores would put it over
# 300 s, and a timeout on one shared cell drops the query from every cell's set.
RMAT_TIMEOUT_S = 900.0
# The scale-up candidates (the pilot, 2026-11-10): generated on the node (gen_scale.sh),
# probed only (scale_probe.sh: every kermit cell and DuckDB, cost-based), never timed. They
# measure what each scale costs, so the thesis sweep can choose its scales from data. Not in
# WORKLOADS: the prescreen, the query sets and the plan never see them.
# - wd1000: upstream watdiv.100M (WatDiv scale 1000) preprocessed by src/scripts/
#   watdiv-preprocess, and the first instantiation of each template of its stress-1000
#   test.1 workload (stage.py). No ground truth: the cells' counts must agree with DuckDB's.
# - h2o1e8, h2o1e9: `bench gen h2o` at N = 1e8 and 1e9 (shuffled), with exact counts.
# - snapyt: `bench gen snap --graph com-youtube`, with the count oracle's counts.
# - rmat24u, rmat24m, rmat24g (the user, 2026-11-12): `bench gen rmat --scale 24` under the
#   uniform, mild and Graph500 skews (268,435,456 edges, 536,870,912 rows), generated with
#   `triangle` (the oracle's count, recorded in meta) but probed on one scan query instead,
#   `Q(X, Y) :- edge(X, Y)` (stage.py): it builds the one `edge` index the grid's queries
#   build, so it measures the build, the space and the peak RSS at scale 24 without a join
#   that would run for hours, and its count (every row) is exact. Graph500 last and optional:
#   its generation is oracle-bound (about 13 h on the dev host).
# The queries the YouTube scale stage keeps (KERMI-1, 2026-12-10): path3 and cycle4 only time
# out at YouTube's size (the pilot), so stage.py drops them on the stage side, and data
# already generated with all four still stages.
YOUTUBE_QUERIES = ("triangle", "clique4")
SCALE: dict[str, list[tuple[str, Path | None]]] = {
    "h2o1e8": [("sw-h2o-1e8", GEN / "h2o-100000000-pilot")],
    "snapyt": [("sw-snap-youtube", GEN / "snap-com-youtube-pilot")],
    "wd1000": [("sw-wd1000", None)],
    "h2o1e9": [("sw-h2o-1e9", GEN / "h2o-1000000000-pilot")],
    **{f"rmat24{skew[0]}": [(f"sw-rmat-24-{skew}", GEN / f"rmat-24-pilot-{skew}")]
       for skew in ("uniform", "mild", "graph500")},
}
RMAT24_ROWS = 2 * 16 * 2**24  # both directions of edge_factor x 2^scale distinct edges
WD1000_OUT = GEN / "watdiv-1000-out"  # the preprocessor's output (gen_scale.sh)
# The thread curve (the pilot's `threads` phase): the parallel builds at these thread
# counts on sw-h2o-1e8, each under its own placement (pin.sh): N <= 4 on node 0's physical
# cores, 8 on every physical core with interleaved memory, 16 on every logical CPU.
THREADS = [1, 2, 4, 8, 16]
# A query whose estimated count or build time exceeds this anywhere goes in the side set.
# The side set is timed by `bench probe` (single runs, verified), not Criterion; the rule is
# the 2026-10-02 sweep's.
# The report schema the harness reads. From v7 (2026-11-02) `iteration` and `end_to_end`
# exclude the join's per-query setup, so v7 numbers are not comparable with v6's. v8
# (2026-11-02, external engines) adds the `system` axis and engine rows and changes no
# metric, so a v7 row is metric-compatible but comes from an older binary than COMMIT's. v9
# (kermit 3576fcb8, 2026-12-19, KERMI-18) removes DuckDB's copy of every index and its
# planning from its timed `build`, keeps planning out of every `end_to_end`, and adds the
# opt-in `planning` metric (`planning_s` in a probe row), so a v9 DuckDB time is not
# comparable with a v8 one; kermit's own metrics are unchanged. The first thesis sweep ran at
# v8 and the second at v9 (KERMI-19). analyse.py checks a run against the schema most of its
# rows have (this one for a sweep at this harness) and flags any row at another version.
SCHEMA = 9
CRIT_MAX_S = 10.0
# Prescreen watchdog. A query whose describe step (one build and one count, `bench probe`)
# runs longer than this is killed and recorded as timed out, which excludes it. 750 s since
# the pilot's first launch (the user, 2026-12-08): the benchmark node ran the same binary
# 1.8-2.5x slower per query than the dev host the old 300 s was set on, so WatDiv q0005 on
# the hash cell (170 s there) timed out and left WatDiv's sets. 300 s x 2.5 keeps the sets
# the design was calibrated on. prescreen.sh reads it; RMAT_TIMEOUT_S stays above it.
QUERY_TIMEOUT_S = 750.0


def watchdog_s(bench: str) -> float:
    """A probe's watchdog for `bench`: RMAT_TIMEOUT_S for R-MAT, QUERY_TIMEOUT_S otherwise.
    probe.py takes it as its default, so a side step (run_bench.sh passes no --timeout) gets
    the watchdog the prescreen gave the same queries. Before this, side steps fell back to
    QUERY_TIMEOUT_S: in the pilot on the benchmark node (2026-12-09) they timed out R-MAT
    queries the prescreen had verified in 380-470 s, and the shared cells after the first
    skipped them."""
    return RMAT_TIMEOUT_S if bench.startswith("sw-rmat-") else QUERY_TIMEOUT_S

CALIB = "calib"
NOWHERE = "c999999999"  # beyond every dictionary: a calib query matches nothing

# Criterion settings of every timed step (run_bench.sh reads SAMPLES from here). The pilot
# runs Criterion's minimum.
SAMPLES = 10 if PILOT else 20
# Seconds per Criterion function beyond warm-up and measurement (analysis, report, process
# work). Calibrated 2026-10-27 on the efficiency A/B's v6 timed steps
# (`-m build iteration space --verify`, TreeTrie, cost-based). With make_plan.py's 1.1
# factor the model gives 1.18x the measured 721 s on WatDiv (123 queries) and 1.03x the
# measured 246 s on JOB template 13 (4 queries).
FN_OVERHEAD = 0.6


# kermit's note for a `materialize` it skipped (kermit/src/bench/run.rs):
# `skipped: {bytes} bytes over {materialize_max_bytes}`.
SKIPPED_MATERIALIZE = re.compile(r"skipped: (\d+) bytes over \d+")


def skipped_materialize_bytes(rec: dict) -> int | None:
    """The bytes a probe's skipped `materialize` would have collected, from its note; None
    when the record has no such note."""
    hit = SKIPPED_MATERIALIZE.fullmatch(rec.get("materialize_note") or "")
    return int(hit.group(1)) if hit else None


def query_seconds(rec: dict, metrics: str, lazy: bool = False, n: int = SAMPLES,
                  mutates: bool = False, k: int = 1) -> float:
    """Estimated wall seconds one query adds to a step, from its prescreen record.

    The record gives B (`build_s`) and t (`count_s`), the `bench probe` single runs, M
    (`materialize_s`, from a probe with `--materialize`), and I (`interval_s`), the describe
    step's wall time: one build, one count, and the drop and report write after it. Under
    the measure layer a timed step's query costs:
    - its describe step, I, which also gives `space` (exact, so no extra cost) and the
      `--verify` count;
    - `iteration` over the describe set: max(1, t) warm-up plus max(1.2, n t) samples.
      Under lazy HashTrie it runs on a fresh build per sample instead: 1 + (n + 1)(B + t);
    - `build`: max(1, B) + max(1.2, n B);
    - `end-to-end` (one build and K = `k` queries per sample, `--queries-per-build`; the K
      sweep sets it): max(1, B + K t) + max(1.2, n (B + K t));
    - `planning` (report v9 on: the engine phase's DuckDB and `e2e` units, and the DuckDB
      re-run, duckdb_rerun.py): max(1, P) +
      max(1.2, n P), with P (`planning_s`) the probe's single-run planning, 0 in a row from a
      binary before v9: planning takes milliseconds, so the function costs its floor;
    - `materialize`: max(1, M) + max(1.2, n M), or 1 + (n + 1)(B + M) on a fresh build per
      sample when materializing changes the built state (`mutates`: Nemo). A query the
      probe skipped records no M: when its bytes (the note, skipped_materialize_bytes) are
      within MATERIALIZE_MAX_BYTES, the step runs it, so M is estimated at 2t (the pilot,
      KERMI-1: materialize 1.1-1.3x count, about 2x on H2O and Oxford); a query the sweep's
      limit still skips adds nothing.
    A side step (`bench probe`) costs I alone.
    """
    b, t, i = rec["build_s"] or 0.0, rec["count_s"] or 0.0, rec["interval_s"]
    m = rec.get("materialize_s")
    skipped = skipped_materialize_bytes(rec)
    if m is None and skipped is not None and skipped <= MATERIALIZE_MAX_BYTES:
        m = 2 * t
    if metrics == "side":
        return i
    s = i + 0.3
    if "iteration" in metrics:
        s += (1 + (n + 1) * (b + t) if lazy else max(1, t) + max(1.2, n * t)) + FN_OVERHEAD
    if "build" in metrics:
        s += max(1, b) + max(1.2, n * b) + FN_OVERHEAD
    if "end-to-end" in metrics:
        e = b + k * t
        s += max(1, e) + max(1.2, n * e) + FN_OVERHEAD
    if "planning" in metrics:
        p = rec.get("planning_s") or 0.0
        s += max(1, p) + max(1.2, n * p) + FN_OVERHEAD
    if "materialize" in metrics and m is not None:
        s += (1 + (n + 1) * (b + m) if mutates else max(1, m) + max(1.2, n * m)) + FN_OVERHEAD
    return s


def all_benches() -> list[tuple[str, str, Path | None]]:
    return [(tag, name, src) for tag, bs in WORKLOADS.items() for name, src in bs]


def scale_benches() -> list[tuple[str, str, Path | None]]:
    return [(tag, name, src) for tag, bs in SCALE.items() for name, src in bs]


def opt_bench(name: str, opt: str, side: bool = False, cell: str | None = None) -> str:
    """The derived benchmark holding `name`'s Criterion set (or side set) under `opt`. The
    sets are per optimiser (select_queries.py, the 2026-10-24 amendment B). The index cell
    and the engines have sets of their own (`<name>-cb-<cell>`, `<name>-cb-<cell>-side`);
    every other cell runs the shared ones."""
    return (f"{name}-{OPT_SHORT[opt]}" + (f"-{cell}" if cell in OWN_SETS else "")
            + ("-side" if side else ""))


def base_bench(bench: str) -> str:
    """`sw-job-8-cb-side` -> `sw-job-8`: the source benchmark of a derived variant."""
    for suffix in ("-side", *(f"-{c}" for c in OWN_SETS), *(f"-{s}" for s in OPT_SHORT.values()),
                   "-pre"):
        bench = bench.removesuffix(suffix)
    return bench


def tag_of(bench: str) -> str:
    base = base_bench(bench)
    for tag, name, _ in all_benches():
        if base == name:
            return tag
    raise KeyError(bench)


# The tiers (the user, 2026-11-18; kermit docs/specs/2026-11-18-thesis-sweep-tiers-design.md).
# Tier 1 is what a Results or Experimentation section has nothing to stand on without, tier 2
# what an examiner will ask of tier 1, tier 3 the ablations and extremes. chain.sh runs them in
# order, each with its own prescreen, query selection and plan, so a cut by the deadline
# leaves every earlier tier complete. `unit_tier` is the one table: prescreen.sh (through
# `probes`), select_queries.py, make_plan.py, review.py and analyse.py all ask it.
TIERS = (1, 2, 3)
WORKLOAD_TIER = {"tri": 1, "rmat": 1, "wd": 1, "job": 1, "h2o": 1, "lubm": 2, "snap": 2,
                 "ox": 3, "lsqb": 3}
# Nemo, and the kermit `mat` units it is compared with: tier 1 on these, 2 on JOB (12.8 h of
# the dev-host engine estimate), 3 elsewhere. DuckDB: tier 2 on tier-1 workloads, else 3.
NEMO_TIER1 = {"rmat", "wd", "h2o"}
# Tier-2 arms: `al` (#116's `all` levels, against the cells' `keys`) everywhere and the
# paper's ablation; on H2O 1e7 also the paper
# unit's build comparators (PAPER: compare its `build` with `p8` and `ps8` only). Every other
# arm, the single-setting ones, is tier 3.
TIER2_ARMS = {"al", *(arm for arm, _, _ in PAPER_ABLATION)}
H2O_TIER2_ARMS = {"p8", "ps8"}
LSQB_UNITS = {"default", "e2e"}  # LSQB runs the four cells and `e2e` only


def is_k_arm(arm: str) -> bool:
    """A K-sweep step's arm, `k<K>` (`al`, the all-levels arm, is none)."""
    return arm[:1] == "k" and arm[1:].isdigit()


def unit_tier(tag: str, cell: str, arm: str, rep: int = 1) -> int | None:
    """The tier of a plan unit or a prescreen probe's unit: its workload tag (`tri` for the
    sanity steps), cell (a shared cell, INDEX or an engine), arm (`default`, `e2e`, `mat`, a
    make_plan.py arm name, or `k<K>` for a K-sweep step) and replicate. Replicates 2-3 are
    tier 2 at the earliest. None: not in the sweep (LSQB runs its four cells and `e2e`).
    The units outside make_plan.py's replicates (the thread curve, the scale probes, WatDiv
    under cardinality) are tiered by their callers (`SCALE_STAGES`, `probes`), not here."""
    if tag == "lsqb" and (cell in ENGINES or arm not in LSQB_UNITS):
        return None
    w = WORKLOAD_TIER[tag]
    if cell == "nemo" or arm == "mat":
        t = 1 if tag in NEMO_TIER1 else 2 if tag == "job" else 3
    elif cell == "duckdb":
        t = 2 if w == 1 else 3
    elif arm in ("default", "e2e", PAPER[0]) or is_k_arm(arm):
        t = w
    elif arm in TIER2_ARMS or (tag == "h2o" and arm in H2O_TIER2_ARMS):
        t = max(2, w)
    else:
        t = 3
    return max(t, 2) if rep >= 2 else t


# The plan files, in run order (make_plan.py --part, chain.sh): tier 2 is split so that its
# scale stages and thread curve run after its replicate 2 and once-only units and before its
# replicate 3, which the deadline cuts first.
PLAN_PARTS = {"t1": 1, "t2": 2, "t2r3": 2, "t3": 3}
# The scale stages of each tier (chain.sh `scale_stages`), in order, with their deadline
# estimates in minutes. They cover the probes only: the thesis sweep reuses the pilot's
# generated data (README, "Setting up the thesis sweep"). Each is the pilot's probe time on
# the node (logs/scale_probe.out, START to END) with about 30 % added, plus the cost of any
# pilot rule since dropped (README, "What changed", 2026-12-12). The thread curve runs after
# H2O 1e8 and has run_bench.sh's own guard.
SCALE_STAGES = {2: [("h2o1e8", "sw-h2o-1e8"), ("rmat24u", "sw-rmat-24-uniform"),
                    ("rmat24m", "sw-rmat-24-mild")],
                3: [("snapyt", "sw-snap-youtube"), ("wd1000", "sw-wd1000"),
                    ("h2o1e9", "sw-h2o-1e9"), ("rmat24g", "sw-rmat-24-graph500")]}
SCALE_EST_MIN = {"h2o1e8": 20, "rmat24u": 40, "rmat24m": 40, "snapyt": 75, "wd1000": 120,
                 "h2o1e9": 240, "rmat24g": 40}
# The pilot's prescreen rows: a copy of its prescreen/ dir, made by hand when the thesis run
# dir is set up (README). The tier gate estimates each tier's prescreen from them, since the
# pilot ran every probe on the same node. Absent in the pilot, whose estimates are then 0.
PILOT_PRESCREEN = RUN / "pilot-prescreen"
PROBE_START_S = 10.0  # per probe beyond its queries: the quiet gate, process start, calib
# The order prescreen.sh's loops visited the workloads in before the tiers, then LSQB.
PRESCREEN_ORDER = ["wd", "lubm", "ox", "rmat", "h2o", "snap", "job", "lsqb"]
# prescreen.sh's H2O guards before the tiers: (cell, make_plan.py arm, guard, flags).
H2O_GUARDS = [
    ("tree", "p8", "parallel8", "--ds-build tree-trie=parallel:8"),
    ("column", "inc", "incremental", "--ds-build column-trie=incremental"),
    ("hash", "inc", "incremental", "--ds-build hash-trie=incremental"),
    ("hash", "r8", "radix8", "--ds-build hash-trie=radix:8"),
    ("hash", "p8", "parallel8", "--ds-build hash-trie=parallel:8"),
    ("hash", "rt", "root-tuples", "--ds-config root-capacity=tuples"),
    ("hash", "ps8", "presized8", "--ds-config root-capacity=tuples --ds-build hash-trie=presized:8"),
    ("hash", "a2", "alg2", "--ds-config root-capacity=tuples,child-capacity=tuples,load-factor=0.8"),
    ("hash", "pr", "pruning-on", "--ds-layout-pruning on"),
    ("hash", "lz", "lazy", "--ds-layout-expansion lazy"),
    ("hash", "fx", "fxhash", "--ds-layout-hasher fxhash"),
]


class Probe(NamedTuple):
    bench: str  # the prescreen variant, `<name>-pre`
    cell: str
    opt: str
    arm: str    # probe.py's --arm: `default` or a guard name
    flags: str  # probe.py's --arm-flags ("" for none)
    out: str    # the file its rows go to, relative to the run dir


def probes(tier: int) -> list[Probe]:
    """Tier `tier`'s prescreen probes, in the order prescreen.sh ran them before the tiers:
    the shared cells, the index cell, the engines, then the guards (seek-linear, H2O's, keys,
    the paper unit, its ablation, materialize), each kept when unit_tier puts its unit in
    this tier. Tier 2 adds WatDiv under `cardinality` on the shared cells, into
    prescreen/cardinality.jsonl, which select_queries.py never reads: a killed cardinality
    probe must not drop a cell from the cost-based sets tier 1 has timed."""
    main, out = "prescreen/probe.jsonl", []
    names = {tag: [n for n, _ in WORKLOADS[tag]] for tag in PRESCREEN_ORDER}

    def add(tag, name, cell, opt, unit_arm, arm="default", flags=""):
        if unit_tier(tag, cell, unit_arm) == tier:
            out.append(Probe(f"{name}-pre", cell, opt, arm, flags, main))

    for tag in PRESCREEN_ORDER:
        for o in OPTS:
            for c in CELLS:
                for n in names[tag]:
                    add(tag, n, c, o, "default")
    for tag in PRESCREEN_ORDER:
        for n in names[tag]:
            add(tag, n, INDEX, "cost-based", "default")
    for tag in PRESCREEN_ORDER:
        for n in names[tag]:
            add(tag, n, "duckdb", "cost-based", "default")
            add(tag, n, "nemo", "cost-based", "default", "default", "--materialize")
    for tag, n in (("wd", "sw-wd"), ("lubm", "sw-lubm")):
        if n in names[tag]:
            for c in ("tree", "column"):
                add(tag, n, c, "cost-based", "sl", "seek-linear", "--ds-layout-seek linear")
    for n in names["h2o"]:
        for c, arm, guard, flags in H2O_GUARDS:
            add("h2o", n, c, "cost-based", arm, guard, flags)
    for tag in PRESCREEN_ORDER:
        for n in names[tag]:
            add(tag, n, "hash", "cost-based", "al", "all-levels", "--ds-layout-levels all")
    for tag in PRESCREEN_ORDER:
        for n in names[tag]:
            add(tag, n, "hash", "cost-based", PAPER[0], PAPER[1], PAPER[2])
    for arm, guard, flags in PAPER_ABLATION:
        for n in names["rmat"]:
            add("rmat", n, "hash", "cost-based", arm, guard, flags)
    for tag in PRESCREEN_ORDER:
        for n in names[tag]:
            for c in (*CELLS, INDEX):
                add(tag, n, c, "cost-based", "mat", "materialize", "--materialize")
    if tier == 2 and "sw-wd" in names["wd"]:
        out += [Probe("sw-wd-pre", c, "cardinality", "default", "", "prescreen/cardinality.jsonl")
                for c in CELLS]
    return out


# (cell, probe arm) -> the arm the pilot's rows name the same configuration by, for
# prescreen_minutes when the rows have none under the probe's own arm: the pilot's hash cell
# ran `all` levels by default, which the `all-levels` guard runs since the hash cell's default
# became `keys` (2026-12-10). The pilot ran the paper unit and its ablation on 8 threads
# (`paper8*`): an overestimate for PAPER_THREADS, whose build is faster. A later sweep's
# prescreen (the first thesis sweep's, as the second's estimates; KERMI-19) names every arm as
# the probes do, so its rows match under the probe's own arm and this map is never consulted:
# through it, `all-levels` would read the `keys` default's rows.
PILOT_PAPER_THREADS = 8
PILOT_ARMS: dict[tuple[str, str], str] = {
    ("hash", "all-levels"): "default",
    **{("hash", guard): guard.replace(f"paper{PAPER_THREADS}", f"paper{PILOT_PAPER_THREADS}", 1)
       for _, guard, _ in (PAPER, *PAPER_ABLATION)},
}


def pilot_row_seconds(r: dict, watchdog: float) -> float:
    """One pilot prescreen row's share of the thesis prescreen: its describe interval, or with
    none the watchdog for a query that timed out, was killed, or was skipped because another
    cell timed out on it (the thesis prescreen runs every cell on its own watchdog, KERMI-1).
    A materialize the pilot's limit skipped but MATERIALIZE_MAX_BYTES runs counts one build,
    one count and M = 2t (query_seconds' estimate), since that row's interval ends at the skip
    line and holds neither."""
    i = r.get("interval_s")
    if i is None:
        return watchdog if r["status"] in ("timeout", "killed", "skipped") else 0.0
    skipped = skipped_materialize_bytes(r)
    if skipped is not None and skipped <= MATERIALIZE_MAX_BYTES:
        return max(i, (r.get("build_s") or 0.0) + 3 * (r.get("count_s") or 0.0))
    return i


def prescreen_minutes(tier: int, pilot: Path = PILOT_PRESCREEN) -> float:
    """Tier `tier`'s prescreen in minutes, from an earlier run's rows for the same probes: the
    pilot's, or a later sweep's (README, "Setting up a second sweep"). A probe's rows are those
    under its own arm, else under the pilot's name for the configuration (PILOT_ARMS). Each
    query counts its pilot_row_seconds, and each probe PROBE_START_S. 0.0 when there are no
    pilot rows (the pilot itself); probes without rows count PROBE_START_S each and are
    reported on stderr."""
    rows = collections.defaultdict(list)
    for f in sorted(pilot.glob("*.jsonl")) if pilot.is_dir() else []:
        for line in f.read_text().splitlines():
            r = json.loads(line)
            if r.get("label") == "pre" and r["query"] != CALIB:
                rows[(r["bench"], r["cell"], r["optimiser"], r["arm"])].append(r)
    if not rows:
        if not PILOT:
            print(f"prescreen-minutes: no pilot rows in {pilot}, so tier {tier}'s prescreen is "
                  "estimated at 0 (README, \"Setting up the thesis sweep\")", file=sys.stderr)
        return 0.0
    s, unmatched = 0.0, 0
    for p in probes(tier):
        watchdog = watchdog_s(p.bench)
        got = (rows.get((p.bench, p.cell, p.opt, p.arm))
               or rows.get((p.bench, p.cell, p.opt, PILOT_ARMS.get((p.cell, p.arm), p.arm)), []))
        unmatched += not got
        s += PROBE_START_S + sum(pilot_row_seconds(r, watchdog) for r in got)
    if unmatched:
        print(f"prescreen-minutes: {unmatched} of tier {tier}'s probes have no pilot rows "
              f"(counted at {PROBE_START_S:.0f} s each)", file=sys.stderr)
    return round(s / 60, 1)


# The K sweep (spec section 3; ksweep.py): a pair of cells crosses when one builds and the
# other iterates faster, each by at least K_NOISE of the larger time (the prescreen's single
# runs); it is kept when its predicted crossover K* lies in (1, K_STAR_MAX], at most K_QUERIES
# queries per tier-1 workload (1 in the pilot). A step estimated over K_STEP_MAX_MIN is
# dropped, as select_queries.py drops an arm over its ARM_MAX_MIN.
K_NOISE = 0.20
K_STAR_MAX = 256
K_QUERIES = 1 if PILOT else 3
K_STEP_MAX_MIN = 40


if __name__ == "__main__":
    import argparse
    import shlex

    # run_bench.sh: `sweep.py cell-args CELL [FLAG ...]`, the step's cell arguments. Read before
    # argparse, since the arm's flags start with `--`.
    if sys.argv[1:2] == ["cell-args"]:
        print(shlex.join(cell_args(sys.argv[2], sys.argv[3:])))
        raise SystemExit(0)

    ap = argparse.ArgumentParser(description="The tiers' lists, for the shell scripts.")
    ap.add_argument("what", choices=["probes", "prescreen-minutes", "scale-stages"])
    ap.add_argument("--tier", type=int, choices=TIERS, required=True)
    a = ap.parse_args()
    if a.what == "probes":  # prescreen.sh: one TSV line per probe, "-" for no flags
        for p in probes(a.tier):
            print("\t".join((p.bench, p.cell, p.opt, p.arm, p.flags or "-", p.out)))
    elif a.what == "prescreen-minutes":  # chain.sh's tier gate
        print(prescreen_minutes(a.tier))
    else:  # chain.sh `scale_stages`
        for cand, bench in SCALE_STAGES.get(a.tier, []):
            print(cand, bench, SCALE_EST_MIN[cand], sep="\t")
