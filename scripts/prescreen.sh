#!/usr/bin/env bash
# The untimed prescreen of one tier (the user, 2026-11-18: the tiers, sweep.py `probes`):
#
#   scripts/prescreen.sh <tier>
#
# One probe per line of `sweep.py probes --tier <tier>` (benchmark, cell, optimiser, arm,
# flags, output file): scripts/probe.py runs `bench probe <b>-pre` with stderr timestamped
# and a per-query watchdog. Probes run strictly sequentially behind the quiet gate: the
# prescreen is untimed, but it would disturb another session's timing. It verifies every
# query of the tier's units and times one build and one count per query. select_queries.py
# turns those times into the sweep's query sets, and make_plan.py into step estimates. The
# list keeps the order below, filtered to the tier; tier 2 also probes WatDiv under
# `cardinality` into prescreen/cardinality.jsonl (the threat-to-validity check of running
# one optimiser), which the selection never reads.
#
# Then the index cell (the binary hash join, the user, 2026-11-03), under cost-based only, on
# every benchmark of every workload. Its probes run after the shared cells', so they cannot
# shape the shared sets (probe.py's skip rule draws on the shared cells only); a query that
# timed out on a shared cell is skipped on it. It landed on 2026-11-03, so this is also its
# first check against every `expected` count.
#
# Then the arm guards, under cost-based:
# - the seek-linear arm on WatDiv and LUBM (tree, column);
# - every H2O arm (build modes and HashTrie Layouts) on both H2O benchmarks, because a
#   build mode at 1e7 rows can be orders slower (ColumnTrie `incremental` was 200x on
#   WatDiv's base relations on 2026-10-07);
# - the `keys` arm (#116) on every benchmark of every workload (hash). It landed on
#   2026-11-02, so the guard is also its first check against every `expected` count.
# - the paper unit (sweep.PAPER, the user, 2026-11-17: the closest-to-paper HashTrie stack)
#   on every benchmark of every workload, and the paper's ablation (sweep.PAPER_ABLATION) on
#   R-MAT, all hash. The join suite runs the stack at presized:2 only, so the guard is also
#   its first check against every `expected` count at sweep.PAPER_THREADS.
# - the `materialize` guard (the engine phase's `mat` units) on every benchmark of every
#   workload, on all four kermit cells: `--materialize` adds one materialize run per query
#   (the full assignment, collected and sorted), which can take far longer than the count
#   or exceed the memory cap.
# Oxford (`ox`, the user, 2026-11-05) runs in every loop like any workload: its 12
# benchmarks are small, and its `expected` counts are DuckDB's (oxford_prepare.py).
# R-MAT (`rmat`, the user, 2026-11-12) runs in every loop too, with the count oracle's
# `expected`, and its probes' watchdog is sweep.RMAT_TIMEOUT_S (900 s) instead of 300 s, so
# rmat-graph500-s14's `clique4` (131-209 s per cell on the dev host) survives slower cores.
#
# The engines (the user, 2026-11-05) come after the index cell, under cost-based only, with
# sets of their own (select_queries.py): DuckDB (`bench probe --engine duckdb`, one thread)
# and Nemo (`--materialize`, since it has no streamed count). These probes are also their
# first check against every `expected` count.
# A guard that times out drops its arm.
#
# Resumable: probe.py skips recorded keys. Exit 3 if any query returned a wrong count or
# failed other than by a timeout or a kill, so the chain stops.
set -uo pipefail
W=$(cd "$(dirname "$0")/.." && pwd)
K=$W/bin/kermit-$(cut -c1-7 "$W/COMMIT")
PY="uv run -q --with pyyaml python -I"
GATE_WINDOW=3
source "$W/scripts/lib.sh"
cd "$W"

status=0
probe() { # bench cell opt [arm flags]
    local b=$1 c=$2 o=$3 arm=${4:-default} flags=${5:-} place to=${PROBE_TIMEOUT:-300}
    place=$(placement_for "$flags" "$b")
    [[ -z ${PROBE_TIMEOUT:-} && $b == sw-rmat-* ]] && to=$RMAT_TIMEOUT  # sweep.RMAT_TIMEOUT_S
    wait_quiet
    echo "== $b $c $o $arm $(date -Is) busy $QUIET_BUSY placement $place"
    scripts/pin.sh "$place" $PY scripts/probe.py "$K" "$b" "$c" "$o" "${OUT:-prescreen/probe.jsonl}" --label pre \
        --arm "$arm" --arm-flags="$flags" --timeout "$to" >> "logs/prescreen/$b.log" 2>&1  # `=`: argparse would read a lone "--materialize" as an option
    local rc=$?
    [ $rc -eq 0 ] || { echo "PRESCREEN_BAD $b $c $o $arm rc=$rc"; status=3; }
}
RMAT_TIMEOUT=$($PY -c "import sys; sys.path.insert(0, 'scripts'); from sweep import RMAT_TIMEOUT_S; print(int(RMAT_TIMEOUT_S))")
benches() { $PY -c "import sys; sys.path.insert(0, 'scripts'); from sweep import WORKLOADS; print(' '.join(n for n, _ in WORKLOADS['$1']))"; }
# Sourced by scale_probe.sh for probe() and benches(), which then runs its own loops.
[ "${PRESCREEN_LIB_ONLY:-0}" = 1 ] && return 0

TIER=${1:?usage: scripts/prescreen.sh <tier>}
mkdir -p logs/prescreen
echo "START prescreen tier $TIER $(date -Is) binary $(sha256sum "$K" | cut -c1-16)"
# Read into an array first, so no probe can read the list from its stdin. A failure of the
# list must stop the prescreen: an empty one would let the chain select from nothing.
list=$($PY scripts/sweep.py probes --tier "$TIER") || { echo "FAILED sweep.py probes --tier $TIER"; exit 1; }
PROBES=()
[ -n "$list" ] && mapfile -t PROBES <<< "$list"
echo "PROBES ${#PROBES[@]}"
for line in "${PROBES[@]}"; do
    IFS=$'\t' read -r b c o arm flags out <<< "$line"
    [ "$flags" = - ] && flags=
    OUT=$out probe "$b" "$c" "$o" "$arm" "$flags"
done
echo "END prescreen tier $TIER $(date -Is) status=$status"
exit $status
