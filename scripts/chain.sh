#!/usr/bin/env bash
# The full sweep, end to end, unattended:
#   host sampler -> environment -> stage the prescreen benchmarks -> prescreen -> select the
#   query sets -> stage the final benchmarks -> plan -> review (estimate, DEADLINE if absent,
#   warnings; never a hold) -> run_bench (sanity, r1, side-r1, r2, side-r2, r3, side-r3,
#   extra) -> [pilot: the scale and thread phases, below] -> CHAIN_EXIT.
# Every stage's failure prints FAILED and stops the chain (the sampler stops with it).
# The binary must exist first (scripts/build.sh).
#
# On the benchmark node (README.md, "Launch"), from the run dir:
#
#   nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c \
#     setsid nohup systemd-run --user --scope -p MemoryMax=640G -p MemorySwapMax=0 \
#       -p OOMPolicy=continue scripts/chain.sh >> logs/chain.log 2>&1 < /dev/null & disown
#
# (`systemd-run --scope` keeps the caller's environment, so numactl and uv stay on PATH.)
#
# The pilot (a PILOT file in the run dir) appends, after run_bench, each stage resumable and
# none fatal to the next (a failure prints SCALE_FAILED and the chain goes on):
#   gen h2o1e8 -> stage scale -> probe sw-h2o-1e8 -> the thread curve (plan-threads.tsv)
#   -> gen snapyt, wd1000, rmat24u, rmat24m -> stage scale -> probe them -> gen h2o1e9
#   -> stage -> probe -> gen rmat24g -> stage -> probe -> check_scale.py.
#
# OOMPolicy=continue matters. Under systemd's default (stop), one OOM kill stops the whole
# scope without a FAILED line; the 2026-10-24 sweep lost 5.6 h that way.
# Relaunching resumes: the prescreen (probe.py) and run_bench skip finished work, and a
# finished selection (queries.json) is reused.
set -u
W=$(cd "$(dirname "$0")/.." && pwd)
PY="uv run -q --with pyyaml python -I"
cd "$W"
fail() { echo "FAILED $1 $(date -Is)"; exit 1; }

echo "CHAIN_START $(date -Is) pid $$"
echo $$ > logs/chain.pid
[ -x "bin/kermit-$(cut -c1-7 COMMIT)" ] || fail "no binary bin/kermit-$(cut -c1-7 COMMIT) (scripts/build.sh)"
# Placement (pin.sh) needs numactl on a host with more than one NUMA node.
scripts/pin.sh serial true || fail "pin.sh cannot place a step (numactl on PATH?)"
setsid nohup python3 -I scripts/host_sampler.py "$W" > logs/sampler.out 2>&1 < /dev/null &
if [ -f environment.txt ]; then
    { echo; echo "# relaunch $(date -Is)"; scripts/environment.sh; } >> environment.txt 2>&1 || fail environment
else
    scripts/environment.sh > environment.txt 2>&1 || fail environment
fi

if [ -f queries.json ]; then
    echo "PRESCREEN_REUSED $(date -Is): queries.json from $(date -Is -r queries.json)"
else
    echo "STAGE_PRE $(date -Is)"
    $PY scripts/stage.py pre > logs/stage-pre.out 2>&1 || fail "stage pre (logs/stage-pre.out)"
    echo "PRESCREEN $(date -Is)"
    scripts/prescreen.sh > logs/prescreen.out 2>&1 || fail "prescreen rc=$? (logs/prescreen.out)"
    echo "SELECT $(date -Is)"
    $PY scripts/select_queries.py > logs/select.out 2>&1
    rc=$?; cat logs/select.out; [ $rc -eq 0 ] || fail "select rc=$rc"
fi
$PY scripts/stage.py final > logs/stage-final.out 2>&1 || fail "stage final (logs/stage-final.out)"
$PY scripts/make_plan.py > plan.tsv 2> logs/make_plan.err || fail "make_plan (logs/make_plan.err)"
$PY scripts/review.py > logs/review.out 2>&1 || fail "review"
cat logs/review.out

echo "RUN_BENCH $(date -Is)"
scripts/run_bench.sh > logs/run_bench.out 2>&1 || fail "run_bench (logs/run_bench.out)"
echo "SKIPPED_BY_DEADLINE $(grep -c '^DEADLINE_SKIP' logs/run_bench.out)"
echo "KILLED_OR_TIMEOUT $(grep -cE '^(KILLED|TIMEOUT) ' logs/run_bench.out)"

if [ -f PILOT ]; then
    soft() { # soft <label> <log> <command...>: a pilot stage whose failure is recorded, not fatal
        local label=$1 log=$2; shift 2
        "$@" >> "$log" 2>&1; local rc=$?
        [ $rc -eq 0 ] || echo "SCALE_FAILED $label rc=$rc ($log) $(date -Is)"
        return $rc
    }
    scale() { # scale <candidate> <benchmark>: generate, stage, probe
        echo "SCALE $1 $(date -Is)"
        soft "gen $1" logs/gen_scale.out scripts/gen_scale.sh "$1" || return 1
        soft "stage $1" logs/stage-scale.out $PY scripts/stage.py scale || return 1
        soft "probe $2" logs/scale_probe.out scripts/scale_probe.sh "$2"
    }
    if scale h2o1e8 sw-h2o-1e8; then
        echo "THREADS $(date -Is)"
        if soft "plan threads" logs/make_plan.err sh -c "$PY scripts/make_plan.py threads > plan-threads.tsv"; then
            PLAN=plan-threads.tsv soft "run threads" logs/run_bench-threads.out scripts/run_bench.sh
        fi
    fi
    scale snapyt sw-snap-youtube
    scale wd1000 sw-wd1000
    scale rmat24u sw-rmat-24-uniform
    scale rmat24m sw-rmat-24-mild
    scale h2o1e9 sw-h2o-1e9   # the longest two last, and optional
    scale rmat24g sw-rmat-24-graph500   # its generation is oracle-bound, about 13 h
    $PY scripts/check_scale.py > logs/check_scale.out 2>&1; echo "CHECK_SCALE rc=$?"
    cat logs/check_scale.out
fi
echo "CHAIN_EXIT=0 $(date -Is)"
