"""Compares a plan from the scripts before the tiers with the tiered parts, by content (every
column but the id): every old step must be in exactly one part, and a part may add only
K-sweep steps (phase k-r<n>) and LSQB steps. Exit 0 when that holds.

    python3 -I compare_plans.py <old plan.tsv> <plan-t1.tsv> [<plan-t2.tsv> ...]"""

import collections
import sys
from pathlib import Path


def rows(path):
    return [tuple(l.rstrip("\n").split("\t")[1:]) for l in Path(path).read_text().splitlines() if l]


def new_only(row):
    return row[0].startswith("k-r") or row[1].startswith("sw-lsqb-")


old = collections.Counter(rows(sys.argv[1]))
new = collections.Counter(r for p in sys.argv[2:] for r in rows(p))
missing, extra = old - new, new - old
added = sum(n for r, n in extra.items() if new_only(r))
bad = {r: n for r, n in extra.items() if not new_only(r)}
print(f"old {sum(old.values())} steps; parts {sum(new.values())}; missing {sum(missing.values())}; "
      f"added K/LSQB {added}; other additions {sum(bad.values())}")
for r in list(missing)[:10]:
    print("  MISSING", r)
for r in list(bad)[:10]:
    print("  EXTRA", r)
sys.exit(1 if missing or bad else 0)
