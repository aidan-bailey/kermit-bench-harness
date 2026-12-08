#!/usr/bin/env bash
# The pilot's scale probes: one `bench probe` per (scale-up candidate, cell), cost-based, on
# the four kermit cells and DuckDB, into prescreen/scale.jsonl (probe.py, label `pre`). They
# record each query's single-run build, count, space and peak RSS, and verify against
# `expected` where the generator wrote one (H2O, SNAP). WatDiv 1000 has none; check_scale.py
# then compares every cell's count with DuckDB's. Nothing here is timed by Criterion, and
# nothing reaches the query sets or the plan.
#
#   scripts/scale_probe.sh <benchmark> ...      e.g. sw-h2o-1e8 sw-snap-youtube sw-wd1000
#
# The watchdog is longer than the prescreen's (PROBE_TIMEOUT, below): a build at 1e8 or 1e9
# rows can take minutes before its first line. Placement is lib.sh's (sw-h2o-1e9 may spill
# to node 1). A benchmark that stage.py did not write (not generated) is skipped.
# Exit 3 if any count is wrong or a probe failed, as the prescreen.
set -uo pipefail
PRESCREEN_LIB_ONLY=1 source "$(dirname "$0")/prescreen.sh"   # probe(), benches(); cd "$W"
OUT=prescreen/scale.jsonl
mkdir -p logs/prescreen
echo "START scale probes $(date -Is) binary $(sha256sum "$K" | cut -c1-16)"
for b in "$@"; do
    [ -f "cache/kermit/benchmarks/$b-pre/benchmark.yml" ] || { echo "SCALE_SKIP $b (not staged)"; continue; }
    case "$b" in
        sw-h2o-1e9 | sw-rmat-24-*) PROBE_TIMEOUT=3600 ;;  # R-MAT: one build of 536,870,912 rows
        sw-wd1000) PROBE_TIMEOUT=300 ;;   # not sweep.QUERY_TIMEOUT_S: its incoming-star templates time out, five cells each
        *) PROBE_TIMEOUT=900 ;;
    esac
    export PROBE_TIMEOUT
    for c in tree column hash index duckdb; do OUT=$OUT probe "$b-pre" $c cost-based; done
done
echo "END scale probes $(date -Is) status=$status"
exit $status
