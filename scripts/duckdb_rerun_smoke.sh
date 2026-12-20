#!/usr/bin/env bash
# Smoke of a v9 binary before its launch: the DuckDB re-run's (README, "The DuckDB re-run") and
# the second thesis sweep's (README, "Setting up a second sweep"). On one small staged
# benchmark, every unit through probe.py (the side steps' path; Nemo with `--materialize`, as
# its prescreen probe), then a kermit cell and DuckDB through `bench run -m end-to-end planning
# --verify` (the Criterion steps' path), at Criterion's minimum. It checks that every row is
# verified at report v9 and, but for Nemo's, which has no planning step, holds a planning value.
# Everything lands in logs/smoke (a scratch SWEEP_RUN with hard links to the staged benchmark),
# nothing in the run dir's results. The staged benchmark comes from SMOKE_FROM's cache (default
# this run dir): a second sweep's cache is empty until its chain stages, so it smokes on the
# first sweep's (SMOKE_FROM="$T").
#
#   nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c scripts/duckdb_rerun_smoke.sh [benchmark]
set -u
W=$(cd "$(dirname "$0")/.." && pwd)
cd "$W"
K=$W/bin/kermit-$(cut -c1-7 COMMIT)
B=${1:-sw-ox-uniform-s1}
S=$W/logs/smoke
export UV_CACHE_DIR=$W/cache/uv   # as lib.sh
PY="uv run -q --with pyyaml python -I"
rm -rf "$S"
mkdir -p "$S/cache/kermit/benchmarks" "$S/reports" && ln -sfn "$W/src" "$S/src" || exit 1
FROM=${SMOKE_FROM:-$W}/cache/kermit/benchmarks
for b in "$B-cb" "$B-cb-index" "$B-cb-duckdb" "$B-cb-nemo"; do
    cp -al "$FROM/$b" "$S/cache/kermit/benchmarks/" || { echo "SMOKE_EXIT=1 ($b is not staged in $FROM)"; exit 1; }
done
rc=0
probe() { # probe <cell> <bench> [arm flags]
    echo "== probe $1 $2 $(date -Is)"
    SWEEP_RUN=$S nice -n 10 scripts/pin.sh serial $PY scripts/probe.py "$K" "$2" "$1" cost-based "$S/probe.jsonl" \
        --label smoke --arm-flags="${3:-}" < /dev/null || { echo "  rc=$?"; rc=1; }
}
crit() { # crit <cell> <bench>
    local cargs
    read -r -a cargs <<< "$($PY scripts/sweep.py cell-args "$1" < /dev/null)"
    echo "== bench run $1 $2 $(date -Is)"
    CRITERION_HOME=$S/criterion KERMIT_WORKSPACE=$S/src XDG_CACHE_HOME=$S/cache nice -n 10 scripts/pin.sh serial \
        "$K" bench --sample-size 10 --measurement-time 1 --warm-up-time 1 --name "smoke-$1" \
        --report-json "$S/reports/$1.json" run "$2" "${cargs[@]}" --optimiser cost-based \
        -m end-to-end planning --verify > "$S/crit-$1.log" 2>&1 < /dev/null || { echo "  rc=$? ($S/crit-$1.log)"; rc=1; }
}
for c in tree column hash; do probe $c "$B-cb"; done
probe index "$B-cb-index"
probe duckdb "$B-cb-duckdb"
probe nemo "$B-cb-nemo" --materialize
crit column "$B-cb"
crit duckdb "$B-cb-duckdb"
python3 -I - "$S" <<'PY' || rc=1
import json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from duckdb_rerun import SCHEMA
s, bad = Path(sys.argv[1]), []
rows = [json.loads(l) for l in (s / "probe.jsonl").read_text().splitlines()] if (s / "probe.jsonl").exists() else []
for cell in ("tree", "column", "hash", "index", "duckdb", "nemo"):
    mine = [r for r in rows if r["cell"] == cell]
    ok = mine and all(r["status"] == "verified" and r["schema_version"] == SCHEMA
                      and (r["planning_s"] is not None or cell == "nemo") for r in mine)
    print(f"probe {cell}: {len(mine)} rows" + ("" if ok else " NOT all verified at v%d with planning" % SCHEMA))
    bad += [] if ok else [cell]
for cell in ("column", "duckdb"):
    rp = s / "reports" / f"{cell}.json"
    reports = json.loads(rp.read_text()) if rp.exists() else []
    fns = [sorted(g["function"] for g in r["criterion_groups"]) for r in reports]
    ok = reports and all(r["schema_version"] == SCHEMA and r["axes"].get("verified") for r in reports) \
        and all(f == ["end_to_end", "planning"] for f in fns)
    print(f"bench run {cell}: {len(reports)} queries" + ("" if ok else f" NOT all verified at v{SCHEMA} with "
                                                           f"end_to_end and planning: {fns[:2]}"))
    bad += [] if ok else [cell]
sys.exit(1 if bad else 0)
PY
echo "SMOKE_EXIT=$rc $(date -Is)"
exit $rc
