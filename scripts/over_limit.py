"""The over-limit re-run (KERMI-3, the user, 2026-12-16): the materialize runs the thesis
sweep's limit (sweep.MATERIALIZE_MAX_BYTES, 64 GiB) skipped, each measured once at
OVER_LIMIT_BYTES, in a run dir of its own so the sweep's dataset keeps one limit (README,
"The over-limit re-run").

The sweep reported these as censored: Nemo counts only by materializing, so over the limit it
ran nothing, and the kermit cells' `materialize` was skipped on the same queries. Each step
here is a side probe (probe.py), as run_bench.sh's side-engines steps run them: Nemo under
arm `default` with `--materialize`, then each kermit cell under arm `mat` with
`--materialize`. Nemo's four come first, so they finish even if the rest is stopped.

A kermit cell materializes into one `Tuples` batch, which holds at most RowId::MAX rows
(kermit-iters: `RowId` is u32), so a query with more answers is Nemo's alone; the steps list
names each such skip.

analyse.py reads the outcome through `results` and `table`: one table per workload, beside
the sweep's own, never pooled into its Criterion medians (the user, 2026-12-16, option A).
PyYAML is imported only where staging needs it, since analyse.py runs on a python3 without it.

    python3 -I over_limit.py stage <thesis run dir>  # <name>-ol: calib + the query
    python3 -I over_limit.py steps                    # bench, cell, arm, flags (or SKIP, reason)
    python3 -I over_limit.py limit                    # OVER_LIMIT_BYTES
"""

from __future__ import annotations

import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sweep import BENCH_DIR, CALIB  # noqa: E402

# (the sweep's benchmark, query): answers x variables x 8 B, from the sweep's prescreen.
QUERIES = [
    ("sw-rmat-uniform-s16", "path3"),   # 2,285,018,038 x 4: 73 GB
    ("sw-ox-zipf-s6", "six-way"),       # 2,026,055,985 x 9: 146 GB
    ("sw-wd", "q0005"),                 # 4,169,173,508 x 5: 167 GB
    ("sw-rmat-graph500-s12", "path3"),  # 4,989,402,276 x 4: 160 GB
]
# Above the largest answer (167 GB = 155 GiB). A kermit cell's peak is higher: its batch
# grows by doubling, and a row wider than 4 sorts into a second buffer (about 330 GiB for
# q0005), which is why over_limit.sh places every step `preferred`.
OVER_LIMIT_BYTES = 192 * 2**30
ROWID_MAX = 2**32 - 1
KERMIT_CELLS = ("tree", "column", "hash", "index")


def ol_bench(name: str) -> str:
    return f"{name}-ol"


def stage(source_run: Path) -> None:
    """Writes <name>-ol for each query: the sweep's calib query and the query, with the
    relations of the sweep's <name>-pre (hard links into the source run's cache)."""
    import yaml
    from stage import write_bench
    for name, query in QUERIES:
        src = source_run / "cache/kermit/benchmarks" / f"{name}-pre"
        d = yaml.safe_load((src / "benchmark.yml").read_text())
        queries = [q for q in d["queries"] if q["name"] in (CALIB, query)]
        assert [q["name"] for q in queries] == [CALIB, query], (name, query, queries)
        assert "expected" in queries[1], f"{name}/{query}: no expected count to verify"
        write_bench(ol_bench(name), d["relations"], queries, src,
                    f"over-limit re-run of {name}-pre/{query} (KERMI-3)",
                    {"variant": "over-limit", "source": str(src),
                     "materialize_max_bytes": OVER_LIMIT_BYTES})


def expected_rows(name: str, query: str) -> int:
    import yaml
    d = yaml.safe_load((BENCH_DIR / ol_bench(name) / "benchmark.yml").read_text())
    return int(next(q["expected"] for q in d["queries"] if q["name"] == query))


def steps() -> list[tuple[str, str, str, str]]:
    """(bench, cell, arm, flags), Nemo's first; a kermit cell the batch limit rules out is
    (bench, cell, "SKIP", reason)."""
    out = [(ol_bench(name), "nemo", "default", "--materialize") for name, _ in QUERIES]
    for name, query in QUERIES:
        rows = expected_rows(name, query)
        for cell in KERMIT_CELLS:
            if rows > ROWID_MAX:
                out.append((ol_bench(name), cell, "SKIP",
                            f"{query}: {rows} answers, over a Tuples batch's {ROWID_MAX} rows"))
            else:
                out.append((ol_bench(name), cell, "mat", "--materialize"))
    return out


def results(run: Path) -> dict[tuple[str, str], dict[str, dict]]:
    """(the sweep's benchmark, query) -> cell -> the latest attempt's row in
    <run>/side/probe.jsonl (labels `ol-a<attempt>`), or, for a cell over_limit.sh skipped,
    {"status": "skipped", "reason": ...} from its SKIP line in logs/chain.log."""
    out, attempt = collections.defaultdict(dict), {}
    probes, log = run / "side/probe.jsonl", run / "logs/chain.log"
    for line in probes.read_text().splitlines() if probes.exists() else []:
        r = json.loads(line)
        m = re.fullmatch(r"ol-a(\d+)", r["label"])
        k = (r["bench"].removesuffix("-ol"), r["query"], r["cell"])
        if m and r["query"] != CALIB and int(m[1]) > attempt.get(k, 0):
            attempt[k] = int(m[1])
            out[k[:2]][k[2]] = r
    # steps() writes a skip's reason as "<query>: <why>".
    for line in log.read_text().splitlines() if log.exists() else []:
        if m := re.fullmatch(r"SKIP (\S+) (\S+): ([^:]+): (.*)", line):
            out[(m[1].removesuffix("-ol"), m[3])][m[2]] = {"status": "skipped", "reason": m[4]}
    return dict(out)


def table(res: dict[tuple[str, str], dict[str, dict]]) -> list[str]:
    """analyse.py's lines for `results` (or part of it): per query its answers, then per cell,
    Nemo first, the one probe's materialize and count seconds and its peak RSS in GiB
    (probe.py's `max_rss_mb` is ru_maxrss / 1024, so MiB)."""
    lines = []
    for (bench, query), cells in sorted(res.items()):
        ans = next((r["answer_rows"] for r in cells.values() if r["status"] == "verified"), None)
        lines.append(f"  {bench.removeprefix('sw-')}/{query}: "
                     + (f"{ans:,} answers" if ans is not None else "no verified row"))
        for cell in ("nemo", *KERMIT_CELLS):
            r = cells.get(cell, {"status": "not run"})
            if r["status"] == "verified":
                lines.append(f"    {cell:7} materialize {r['materialize_s']:8.1f} s   count "
                             f"{r['count_s']:7.1f} s   peak {r['max_rss_mb'] / 1024:6.1f} GiB")
            else:
                lines.append(f"    {cell:7} {r['status']}" + (f": {r['reason']}" if "reason" in r else ""))
    return lines


def main() -> int:
    mode = sys.argv[1]
    if mode == "stage":
        stage(Path(sys.argv[2]).resolve())
    elif mode == "steps":
        for s in steps():
            print("\t".join(s))
    elif mode == "limit":
        print(OVER_LIMIT_BYTES)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
