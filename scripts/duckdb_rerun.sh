#!/usr/bin/env bash
# The DuckDB re-run (duckdb_rerun.py; README, "The DuckDB re-run"), from its own run dir,
# unattended, each stage resumable:
#   host sampler -> environment -> the plan's timed steps (run_bench.sh on plan-duckdb.tsv:
#   `engines`, then `side-engines`) -> the scale probes (scale_probe.sh, each candidate the
#   re-run staged) -> check_scale.py -> CHAIN_EXIT.
# The plan and the staged benchmarks are made by hand first (duckdb_rerun.py plan, stage), so
# the plan can be read before anything runs. DEADLINE (a unix time, or 0 for none) is written
# by hand too, as for the sweep: a step or a scale stage that does not fit is skipped, and the
# scale probes come last, so they are cut first.
# SCALE_CELLS (scale_probe.sh) names the kermit cells the scale probes run beside DuckDB:
# all four by default, none with `SCALE_CELLS=`. SCALE=0 leaves the scale probes out.
# A wrong count or a panic in a timed step prints FAILED and stops; a scale stage's failure
# prints SCALE_FAILED and the run goes on. A relaunch skips finished steps (run_bench.sh),
# recorded probes (probe.py) and finished scale stages (logs/scale-done-<candidate>).
#
#   nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c sh -c 'echo 1000 > /proc/self/oom_score_adj \
#     && exec setsid nohup scripts/duckdb_rerun.sh >> logs/chain.log 2>&1 < /dev/null' & disown
set -u
W=$(cd "$(dirname "$0")/.." && pwd)
PY="uv run -q --with pyyaml python -I"
cd "$W"
source scripts/lib.sh   # fits
fail() { echo "FAILED $1 $(date -Is)"; exit 1; }
PLAN=plan-duckdb.tsv

echo "CHAIN_START $(date -Is) pid $$ (DuckDB re-run)"
echo $$ > logs/chain.pid
[ -x "bin/kermit-$(cut -c1-7 COMMIT)" ] || fail "no binary bin/kermit-$(cut -c1-7 COMMIT) (scripts/build.sh)"
[ -s "$PLAN" ] || fail "no $PLAN (scripts/duckdb_rerun.py plan <thesis run dir>)"
[ -f DEADLINE ] || fail "no DEADLINE: write the budget by hand (a unix time, or 0 for none)"
unstaged=$(cut -f3 "$PLAN" | sort -u | while read -r b; do
    [ -f "cache/kermit/benchmarks/$b/benchmark.yml" ] || echo "$b"; done | head -3 | xargs)
[ -z "$unstaged" ] || fail "not staged: $unstaged (scripts/duckdb_rerun.py stage <thesis run dir>)"
scripts/pin.sh serial true || fail "pin.sh cannot place a step (numactl on PATH?)"
setsid nohup python3 -I scripts/host_sampler.py "$W" > logs/sampler.out 2>&1 < /dev/null &
if [ -f environment.txt ]; then
    { echo; echo "# relaunch $(date -Is)"; scripts/environment.sh; } >> environment.txt 2>&1 || fail environment
else
    scripts/environment.sh > environment.txt 2>&1 || fail environment
fi

[ -f logs/run_bench-duckdb.out ] && mv logs/run_bench-duckdb.out logs/run_bench-duckdb.out.prev
echo "RUN_BENCH duckdb $(date -Is)"
PLAN=$PLAN scripts/run_bench.sh > logs/run_bench-duckdb.out 2>&1 || fail "run_bench (logs/run_bench-duckdb.out)"
echo "SKIPPED_BY_DEADLINE $(grep -c '^DEADLINE_SKIP' logs/run_bench-duckdb.out)"
echo "KILLED_OR_TIMEOUT $(grep -cE '^(KILLED|TIMEOUT) ' logs/run_bench-duckdb.out)"

if [ "${SCALE:-1}" = 1 ]; then
    stages=()
    for tier in 2 3; do
        list=$($PY scripts/sweep.py scale-stages --tier "$tier" < /dev/null) || fail "sweep.py scale-stages --tier $tier"
        [ -n "$list" ] && mapfile -t -O "${#stages[@]}" stages <<< "$list"
    done
    for line in "${stages[@]}"; do
        IFS=$'\t' read -r cand bench est <<< "$line"
        if [ -f "logs/scale-done-$cand" ]; then echo "SCALE_REUSED $cand: done in an earlier launch"; continue; fi
        if [ ! -f "cache/kermit/benchmarks/$bench-pre/benchmark.yml" ]; then echo "SCALE_SKIP $cand: $bench-pre is not staged"; continue; fi
        if ! fits "$est"; then echo "DEADLINE_SKIP scale $cand est $est min $(date -Is)"; continue; fi
        echo "SCALE $cand $(date -Is)"
        scripts/scale_probe.sh "$bench" >> logs/scale_probe.out 2>&1 < /dev/null; rc=$?
        if [ $rc -eq 0 ]; then touch "logs/scale-done-$cand"
        else echo "SCALE_FAILED probe $bench rc=$rc (logs/scale_probe.out) $(date -Is)"; fi
    done
    if [ -f prescreen/scale.jsonl ]; then
        $PY scripts/check_scale.py > logs/check_scale.out 2>&1 < /dev/null; echo "CHECK_SCALE rc=$?"
        cat logs/check_scale.out
    fi
fi
echo "CHAIN_EXIT=0 $(date -Is)"
