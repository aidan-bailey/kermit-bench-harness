#!/usr/bin/env bash
# The sweep, end to end, unattended, in three tiers (the user, 2026-11-18; kermit
# docs/specs/2026-11-18-thesis-sweep-tiers-design.md):
#   host sampler -> environment -> for each tier N in 1 2 3:
#     [HOLD-t<N>] -> gate -> stage pre -> prescreen N -> select N -> stage final ->
#     tier 1: plan, review, run t1;
#     tier 2: t2 (replicate 2, then the once-only units) -> scale stages (H2O 1e8, the thread
#             curve, R-MAT scale 24 uniform and mild) -> t2r3 (replicate 3);
#     tier 3: t3 -> scale stages (SNAP com-youtube, WatDiv 1000, H2O 1e9, R-MAT 24 Graph500)
#   -> check_scale.py -> CHAIN_EXIT.
# The gate ends the chain (TIER_CUT N) when an earlier tier lost a step or a scale stage to
# the deadline, or when the tier's prescreen, estimated from the pilot's (sweep.py
# prescreen-minutes), would not fit it; so a cut leaves every earlier tier complete. HOLD-t<N>
# (made by hand) pauses before tier N, up to HOLD_TIER_MAX_S (default a day), and the gate is
# taken after it, so a deadline moved during the hold counts.
# Every stage's failure prints FAILED and stops the chain (the sampler stops with it), except
# the scale stages, whose failures print SCALE_FAILED and let it go on.
# The binary must exist first (scripts/build.sh).
#
# On the benchmark node (README.md, "Launch"), from the run dir:
#
#   nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c sh -c 'echo 1000 > /proc/self/oom_score_adj \
#     && exec setsid nohup scripts/chain.sh >> logs/chain.log 2>&1 < /dev/null' & disown
#
# (The benchmark node, 2026-12-08: no root and no linger, which a university machine must not be given,
# so no `systemd-run --user` scope: the user manager, and the scope with it, stops when the
# last session ends. KillUserProcesses is off there, so a setsid'd chain outlives the logout.
# oom_score_adj 1000, inherited by every step, makes the chain's step the kernel OOM killer's
# first choice over anything else on the node; it arrives as SIGKILL, which probe.py and
# run_bench.sh record as killed. `numactl --membind=0` caps every serial and socket step at
# node 0's memory.)
#
# Where linger is on, the scope variant adds a cap for the whole chain:
#   ... -c setsid nohup systemd-run --user --scope -p MemoryMax=640G -p MemorySwapMax=0 \
#       -p OOMPolicy=continue scripts/chain.sh >> logs/chain.log 2>&1 < /dev/null & disown
# OOMPolicy=continue matters there. Under systemd's default (stop), one OOM kill stops the
# whole scope without a FAILED line; the 2026-10-24 sweep lost 5.6 h that way.
# Relaunching resumes: the prescreen (probe.py) and run_bench skip finished work, and a
# tier's finished selection (queries-t<N>.json) is reused. A step that ended KILLED or TIMEOUT
# is retried on a relaunch when there is time, and a deadline skip of it cuts nothing; a scale
# stage done in an earlier launch is not redone.
set -u
W=$(cd "$(dirname "$0")/.." && pwd)
PY="uv run -q --with pyyaml python -I"
cd "$W"
source scripts/lib.sh   # fits
fail() { echo "FAILED $1 $(date -Is)"; exit 1; }

echo "CHAIN_START $(date -Is) pid $$"
echo $$ > logs/chain.pid
[ -x "bin/kermit-$(cut -c1-7 COMMIT)" ] || fail "no binary bin/kermit-$(cut -c1-7 COMMIT) (scripts/build.sh)"
# The thesis sweep's budget is the user's (review.py refuses to guess one): stop now, not
# after tier 1's prescreen. The pilot writes DEADLINE 0 itself.
[ -f PILOT ] || [ -f DEADLINE ] || fail "no DEADLINE: write the budget by hand (a unix time, or 0 for none)"
# Placement (pin.sh) needs numactl on a host with more than one NUMA node.
scripts/pin.sh serial true || fail "pin.sh cannot place a step (numactl on PATH?)"
setsid nohup python3 -I scripts/host_sampler.py "$W" > logs/sampler.out 2>&1 < /dev/null &
if [ -f environment.txt ]; then
    { echo; echo "# relaunch $(date -Is)"; scripts/environment.sh; } >> environment.txt 2>&1 || fail environment
else
    scripts/environment.sh > environment.txt 2>&1 || fail environment
fi

cut=0  # 1 once a step or a scale stage of this launch was skipped by the deadline

soft() { # soft <label> <log> <command...>: a stage whose failure is recorded, not fatal
    local label=$1 log=$2; shift 2
    "$@" >> "$log" 2>&1; local rc=$?
    [ $rc -eq 0 ] || echo "SCALE_FAILED $label rc=$rc ($log) $(date -Is)"
    return $rc
}

deadline_cut() { # deadline_cut <run_bench output>: true when it skipped, for the deadline, a
                 # step no earlier launch lost. A step that ended KILLED or TIMEOUT before is
                 # retried when there is time, and cuts nothing when there is none: its tier is
                 # as complete as that launch left it.
    local id
    for id in $(awk '/^DEADLINE_SKIP/ {print $2}' "$1"); do
        tail -n1 "logs/steps/$id.log" 2>/dev/null | grep -qE '^END (KILLED|TIMEOUT)' || return 0
    done
    return 1
}

hold_tier() { # hold_tier <tier>: the opt-in pause before a tier (HOLD-t<tier>, made by hand)
    local f="HOLD-t$1" held=0
    [ -f "$f" ] || return 0
    echo "HOLD tier $1 $(date -Is): waiting up to ${HOLD_TIER_MAX_S:-86400} s for $f to be removed"
    while [ -f "$f" ] && [ "$held" -lt "${HOLD_TIER_MAX_S:-86400}" ]; do sleep 60; held=$((held + 60)); done
    echo "HOLD_END tier $1 $(date -Is) after $held s$([ -f "$f" ] && echo ' (expired)')"
    rm -f "$f"
}

gate() { # gate <tier>: whether the tier may start
    local n=$1 m
    [ "$n" -eq 1 ] && return 0
    if [ "$cut" -ne 0 ]; then
        echo "TIER_CUT $n: an earlier tier was cut by the deadline $(date -Is)"; return 1
    fi
    [ -f "queries-t$n.json" ] && return 0  # its prescreen already ran
    m=$($PY scripts/sweep.py prescreen-minutes --tier "$n") || fail "sweep.py prescreen-minutes --tier $n"
    fits "$m" && return 0
    echo "TIER_CUT $n: its prescreen (est. $m min from the pilot's) does not fit the deadline $(date -Is)"
    return 1
}

select_tier() { # select_tier <tier>: the tier's prescreen and query sets, unless already done
    local n=$1 rc
    if [ -f "queries-t$n.json" ]; then
        echo "PRESCREEN_REUSED tier $n: queries-t$n.json from $(date -Is -r "queries-t$n.json")"
        cp "queries-t$n.json" queries.json || fail "cp queries-t$n.json"  # stage.py, make_plan.py and review.py read the latest tier's
        return 0
    fi
    echo "STAGE_PRE tier $n $(date -Is)"
    $PY scripts/stage.py pre > logs/stage-pre.out 2>&1 || fail "stage pre (logs/stage-pre.out)"
    echo "PRESCREEN tier $n $(date -Is)"
    # Appended, not truncated: a relaunch keeps the earlier launches' probe lines (each launch
    # opens with its own START line), whose rows probe.py then skips.
    scripts/prescreen.sh "$n" >> "logs/prescreen-t$n.out" 2>&1 || fail "prescreen tier $n rc=$? (logs/prescreen-t$n.out)"
    echo "SELECT tier $n $(date -Is)"
    $PY scripts/select_queries.py --tier "$n" > "logs/select-t$n.out" 2>&1
    rc=$?; cat "logs/select-t$n.out"; [ $rc -eq 0 ] || fail "select tier $n rc=$rc"
}

run_part() { # run_part <part>: plan, review and run plan-<part>.tsv (sweep.PLAN_PARTS)
    local p=$1
    $PY scripts/make_plan.py --part "$p" > "plan-$p.tsv" 2>> logs/make_plan.err || fail "make_plan $p (logs/make_plan.err)"
    $PY scripts/review.py "plan-$p.tsv" > "logs/review-$p.out" 2>&1 || { cat "logs/review-$p.out"; fail "review $p"; }
    cat "logs/review-$p.out"
    [ -f "logs/run_bench-$p.out" ] && mv "logs/run_bench-$p.out" "logs/run_bench-$p.out.prev"  # the last launch's, which a FAILED line may name
    echo "RUN_BENCH $p $(date -Is)"
    PLAN="plan-$p.tsv" scripts/run_bench.sh > "logs/run_bench-$p.out" 2>&1 || fail "run_bench $p (logs/run_bench-$p.out)"
    echo "SKIPPED_BY_DEADLINE $p $(grep -c '^DEADLINE_SKIP' "logs/run_bench-$p.out")"
    echo "KILLED_OR_TIMEOUT $p $(grep -cE '^(KILLED|TIMEOUT) ' "logs/run_bench-$p.out")"
    if deadline_cut "logs/run_bench-$p.out"; then cut=1; fi
    return 0
}

threads() { # the thread curve on sw-h2o-1e8 (make_plan.py threads), after its scale probe;
            # non-zero unless every step of it is done: 1 when it failed, 2 when the
            # deadline cut it (cut is then set). A step of it that ended KILLED or TIMEOUT
            # counts as done: once the curve is marked done it is not retried.
    local rc
    echo "THREADS $(date -Is)"
    soft "plan threads" logs/make_plan.err sh -c "$PY scripts/make_plan.py threads > plan-threads.tsv" || return 1
    PLAN=plan-threads.tsv scripts/run_bench.sh > logs/run_bench-threads.out 2>&1; rc=$?
    if [ $rc -ne 0 ]; then
        echo "SCALE_FAILED run threads rc=$rc (logs/run_bench-threads.out) $(date -Is)"; return 1
    fi
    if deadline_cut logs/run_bench-threads.out; then cut=1; return 2; fi
    return 0
}

scale_stages() { # scale_stages <tier>: generate (skipped when the output exists), stage and
                 # probe each of the tier's scale-up candidates, if its estimate fits.
                 # A stage done in an earlier launch (logs/scale-done-<candidate>) is skipped
                 # before its estimate is checked. A stage that failed
                 # (logs/scale-failed-<candidate>) is retried when it fits; when it does not,
                 # it cuts nothing, as a step an earlier launch lost does not. One the
                 # deadline skipped, or interrupted, has no marker and cuts.
    local line cand bench est list done_mark failed_mark rc stages=()
    list=$($PY scripts/sweep.py scale-stages --tier "$1") || fail "sweep.py scale-stages --tier $1"
    [ -n "$list" ] && mapfile -t stages <<< "$list"
    for line in "${stages[@]}"; do
        IFS=$'\t' read -r cand bench est <<< "$line"
        done_mark="logs/scale-done-$cand" failed_mark="logs/scale-failed-$cand"
        if [ -f "$done_mark" ]; then
            echo "SCALE_REUSED $cand: done in an earlier launch"; continue
        fi
        if ! fits "$est"; then
            if [ -f "$failed_mark" ]; then  # an earlier launch's loss: retried only when there is time
                echo "SCALE_NOT_RETRIED $cand: failed in an earlier launch; est $est min does not fit $(date -Is)"
            else
                echo "DEADLINE_SKIP scale $cand est $est min $(date -Is)"; cut=1
            fi
            continue
        fi
        echo "SCALE $cand $(date -Is)"
        soft "gen $cand" logs/gen_scale.out scripts/gen_scale.sh "$cand" || { touch "$failed_mark"; continue; }
        soft "stage $cand" logs/stage-scale.out $PY scripts/stage.py scale || { touch "$failed_mark"; continue; }
        if [ ! -f "cache/kermit/benchmarks/$bench-pre/benchmark.yml" ]; then  # scale_probe.sh would skip it, rc 0
            echo "SCALE_FAILED stage $cand: $bench-pre was not staged $(date -Is)"; touch "$failed_mark"; continue
        fi
        soft "probe $bench" logs/scale_probe.out scripts/scale_probe.sh "$bench" || { touch "$failed_mark"; continue; }
        if [ "$cand" = h2o1e8 ]; then
            threads; rc=$?
            [ $rc -eq 1 ] && touch "$failed_mark"
            [ $rc -eq 2 ] && rm -f "$failed_mark"  # this launch's loss is the deadline's: it cuts
            [ $rc -eq 0 ] || continue
        fi
        rm -f "$failed_mark"; touch "$done_mark"
    done
    return 0
}

for N in 1 2 3; do
    [ "$cut" -ne 0 ] || hold_tier "$N"  # no hold before a certain TIER_CUT
    gate "$N" || break
    echo "TIER $N $(date -Is)"
    select_tier "$N"
    $PY scripts/stage.py final > logs/stage-final.out 2>&1 || fail "stage final (logs/stage-final.out)"
    case $N in
        1) run_part t1 ;;
        2) run_part t2; scale_stages 2; run_part t2r3 ;;
        3) run_part t3; scale_stages 3 ;;
    esac
    echo "TIER_DONE $N cut=$cut $(date -Is)"
done
if [ -f prescreen/scale.jsonl ]; then
    $PY scripts/check_scale.py > logs/check_scale.out 2>&1; echo "CHECK_SCALE rc=$?"
    cat logs/check_scale.out
fi
echo "CHAIN_EXIT=0 $(date -Is)"
