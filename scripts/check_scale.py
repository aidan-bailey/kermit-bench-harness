"""The pilot's scale-up report: what each candidate cost to generate (logs/gen_scale.out's
MEASURE lines) and to probe (prescreen/scale.jsonl), and whether its counts hold.

    python3 -I scripts/check_scale.py

Per candidate and cell: queries verified, unverified (no `expected`), timed out, killed or
wrong; the summed single-run build and count; the largest peak RSS. Then the count check:
for a candidate without `expected` (WatDiv 1000), every kermit cell's `answer_rows` must
equal DuckDB's on every query both ran, which stands in for ground truth. Exit 3 on a wrong
count or a disagreement, so the chain records it.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sweep import CALIB, RUN  # noqa: E402

KERMIT = ("tree", "column", "hash", "index")


def main() -> int:
    gen = RUN / "logs/gen_scale.out"
    if gen.exists():
        print("generation (wall, peak RSS of the largest process):")
        for m in re.finditer(r"^MEASURE (\S+) rc=(\d+) wall_s=([\d.]+) max_rss_mb=(\d+)",
                             gen.read_text(), re.M):
            print(f"  {m[1]}: rc {m[2]}, {float(m[3]) / 60:.1f} min, {int(m[4]) / 1024:.1f} GiB")
    path = RUN / "prescreen/scale.jsonl"
    if not path.exists():
        print("no scale probes yet")
        return 0
    recs = [json.loads(l) for l in path.read_text().splitlines()]
    by = defaultdict(dict)  # (bench, cell) -> query -> record
    for r in recs:
        if r["query"] != CALIB:
            by[(r["bench"].removesuffix("-pre"), r["cell"])][r["query"]] = r
    bad = []
    for bench in sorted({b for b, _ in by}):
        print(f"{bench}:")
        for cell in (*KERMIT, "duckdb"):
            qs = by.get((bench, cell))
            if not qs:
                continue
            n = defaultdict(int)
            for r in qs.values():
                n[r["status"]] += 1
                if r["status"] in ("wrong", "fail"):
                    bad.append((bench, cell, r["query"], r["status"]))
            build = sum(r.get("build_s") or 0.0 for r in qs.values())
            count = sum(r.get("count_s") or 0.0 for r in qs.values())
            rss = max((r.get("max_rss_mb") or 0.0 for r in qs.values()), default=0.0)
            print(f"  {cell:7} {dict(n)}  build {build:.1f} s, count {count:.1f} s, "
                  f"peak {rss / 1024:.1f} GiB")
        duck = by.get((bench, "duckdb"), {})
        disagree = [(cell, q, r["answer_rows"], duck[q]["answer_rows"])
                    for cell in KERMIT for q, r in by.get((bench, cell), {}).items()
                    if q in duck and r.get("answer_rows") is not None
                    and duck[q].get("answer_rows") is not None
                    and r["answer_rows"] != duck[q]["answer_rows"]]
        compared = sum(1 for cell in KERMIT for q, r in by.get((bench, cell), {}).items()
                       if q in duck and r.get("answer_rows") is not None
                       and duck[q].get("answer_rows") is not None)
        print(f"  counts against DuckDB: {compared} compared, {len(disagree)} disagree")
        for d in disagree:
            print(f"    DISAGREE {bench} {d[0]} {d[1]}: kermit {d[2]}, duckdb {d[3]}")
            bad.append((bench, d[0], d[1], "disagrees with duckdb"))
    if bad:
        print("WRONG COUNTS, FAILURES OR DISAGREEMENTS:")
        for b in bad:
            print("  ", b)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
