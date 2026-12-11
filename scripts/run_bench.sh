#!/usr/bin/env bash
# The sweep's runner: the 2026-10-24 sweep's, which was adapted from the 2026-10-07 sweep's
# run_bench.sh. Executes plan.tsv line by line, strictly sequentially. Before each line it
# waits for a quiet host (lib.sh): < 1.5 other busy cores over a 3 s window, no contended
# host sample in the last 2 min, and no other session's timed kermit run.
# - A `bench run` line writes reports/<id>.json and logs/steps/<id>.log.
# - A `side` line appends to side/probe.jsonl (probe.py, label side-r<rep>-a<attempt>, with
#   the line's arm and flags). probe.py runs `bench probe`, whose report is kept under
#   side/work/.
# - An engine cell (`duckdb`, `nemo`) runs `--engine <name>` instead of `-i`/`-a`.
# A line whose log already ends in "END rc=0" is skipped, so a rerun resumes.
#
# Failures: a wrong count or a panic (any other non-zero exit) stops the run. A step killed
# by the chain's memory cap (rc 137) or by its own timeout (rc 124; 4 x its estimate +
# 10 min) is logged KILLED / TIMEOUT and the run goes on: one step must not lose the night.
#
# Contention (the user, 2026-10-08: "pause yourself"): after a step, the host samples
# covering it are read (lib.sh `contention_during`); a contended step's log and report go
# to logs/superseded/ and reports/superseded/ as <id>.a<attempt>.*, and the step re-runs
# once the gate opens, up to MAX_ATTEMPTS times; a step still contended on its last attempt
# is kept and announced as CONTENDED_KEPT.
#
# Deadline guard: DEADLINE holds a unix time (lib.sh's `fits` rereads it, so it can be moved
# mid-run); a step whose est_min would end past it is skipped (DEADLINE_SKIP), checked
# before and after the quiet gate, and later steps that still fit run.
#
# Placement (the pilot, 2026-11-10): every step runs under scripts/pin.sh, placed by its
# flags and benchmark (lib.sh `placement_for`); the step log records the numactl line.
# PLAN names the plan file (default plan.tsv; the pilot's thread curve is plan-threads.tsv).
#
#   [PLAN=plan.tsv] scripts/run_bench.sh [phase ...]     (no phase = all)
set -uo pipefail

W=$(cd "$(dirname "$0")/.." && pwd)
K=${KERMIT_BIN:-$W/bin/kermit-$(cut -c1-7 "$W/COMMIT")}
export CRITERION_HOME=$W/criterion   # outside every worktree
export KERMIT_WORKSPACE=$W/src       # git archive of COMMIT: benchmarks/ can't move mid-run
export XDG_CACHE_HOME=$W/cache       # the sweep's own derived benchmarks; ~/.cache/kermit is never read
GATE_WINDOW=3
MAX_ATTEMPTS=${MAX_ATTEMPTS:-3}
PY="uv run -q --with pyyaml python -I"
source "$W/scripts/lib.sh"
cd "$W"
# sweep.MATERIALIZE_MAX_BYTES, passed to every `bench run` (probe.py passes it to `bench probe`).
MAT_MAX=$($PY -c "import sys; sys.path.insert(0, 'scripts'); from sweep import MATERIALIZE_MAX_BYTES; print(MATERIALIZE_MAX_BYTES)")
[[ $MAT_MAX =~ ^[0-9]+$ ]] || { echo "run_bench.sh: cannot read MATERIALIZE_MAX_BYTES from sweep.py"; echo "RUN_EXIT=1"; exit 1; }

phases=" $* "
PLAN=${PLAN:-plan.tsv}
# CRIT_SAMPLES, not SAMPLES: lib.sh's SAMPLES is the host-samples file contention_during reads.
CRIT_SAMPLES=$(python3 -I -c "import sys; sys.path.insert(0, '$W/scripts'); from sweep import SAMPLES; print(SAMPLES)")
CRIT=(--sample-size "$CRIT_SAMPLES" --measurement-time 1 --warm-up-time 1)

echo "START run_bench $(date -Is) plan $PLAN phases:${phases} samples $CRIT_SAMPLES binary $(sha256sum "$K" | cut -c1-16)"
# Review hold (2026-10-24): the session reviews the real plan's estimate before the timed
# phase. HOLD is created by hand and released by deleting it; it expires after HOLD_MAX_S,
# so an unattended hold cannot idle the host for long.
if [ -f HOLD ]; then
    echo "HOLD $(date -Is): waiting up to ${HOLD_MAX_S:-1800} s for HOLD to be removed"
    held=0
    while [ -f HOLD ] && [ "$held" -lt "${HOLD_MAX_S:-1800}" ]; do sleep 10; held=$((held + 10)); done
    echo "HOLD_END $(date -Is) after $held s$([ -f HOLD ] && echo ' (expired)')"
    rm -f HOLD
fi
mkdir -p logs/steps logs/superseded reports/superseded side
while IFS=$'\t' read -r id phase bench query cell opt metrics rep arm flags est_min; do
    [ "$phases" = "  " ] || [[ "$phases" == *" $phase "* ]] || continue
    log=logs/steps/$id.log
    if [ -f "$log" ] && tail -n1 "$log" | grep -q '^END rc=0'; then continue; fi
    qargs=(); [ "$query" = "-" ] || qargs=(-q "$query")
    extra=(); [ "$flags" = "-" ] || read -r -a extra <<< "$flags"
    read -r -a mlist <<< "$metrics"
    # The cell's arguments, from sweep.cell_args (one table; the hash cell adds its `keys`
    # levels unless the arm states its own). Its stdin is /dev/null, like every command in
    # this loop, which reads the plan on stdin.
    read -r -a cargs <<< "$($PY scripts/sweep.py cell-args "$cell" "${extra[@]}" < /dev/null)"
    [ "${#cargs[@]}" -gt 0 ] || { echo "run_bench.sh: no cell arguments for $id (cell $cell)"; echo "RUN_EXIT=1"; exit 1; }
    limit=$(awk -v e="$est_min" 'BEGIN {printf "%d", 4 * e * 60 + 600}')
    place=$(placement_for "$flags" "$bench")
    for attempt in $(seq "$MAX_ATTEMPTS"); do
        fits "$est_min" || { echo "DEADLINE_SKIP $id est ${est_min} min $(date -Is)"; continue 2; }
        wait_quiet
        fits "$est_min" || { echo "DEADLINE_SKIP $id est ${est_min} min $(date -Is) (after the gate)"; continue 2; }
        {
            echo "START $id $(date -Is) attempt $attempt"
            echo "plan: phase=$phase bench=$bench query=$query cell=$cell optimiser=$opt metrics=$metrics replicate=$rep arm=$arm flags=$flags est_min=$est_min"
            awk '/MHz/ {s+=$4; n++} END {printf "mean core MHz at start: %.0f\n", s/n}' /proc/cpuinfo
            echo "loadavg at start: $(cat /proc/loadavg)"
            echo "busy cores (others) at start: $QUIET_BUSY"
            echo "placement: $place: $(scripts/pin.sh describe "$place")"
        } > "$log"
        echo "RUN $id $(date -Is) load $(cut -d' ' -f1 /proc/loadavg) busy $QUIET_BUSY$( [ "$attempt" -gt 1 ] && echo " attempt $attempt")"
        t0=$(date +%s)
        if [ "$metrics" = side ]; then
            # The arm and its flags reach the probe (the engine phase's side steps pass
            # `--materialize`); the replicates' side steps are arm `default`, no flags.
            timeout -k 30 "$limit" scripts/pin.sh "$place" $PY scripts/probe.py "$K" "$bench" "$cell" "$opt" side/probe.jsonl \
                --label "side-r$rep-a$attempt" --arm "$arm" --arm-flags="${extra[*]}" \
                >> "$log" 2>&1 < /dev/null
        else
            timeout -k 30 "$limit" scripts/pin.sh "$place" "$K" bench "${CRIT[@]}" --name "s${id%%-*}" \
                --report-json "reports/$id.json" \
                run "$bench" "${qargs[@]}" "${cargs[@]}" --optimiser "$opt" \
                --materialize-max-bytes "$MAT_MAX" "${extra[@]}" -m "${mlist[@]}" --verify >> "$log" 2>&1 < /dev/null
        fi
        rc=$?
        t1=$(date +%s)
        echo "loadavg at end: $(cat /proc/loadavg)" >> "$log"
        if [ "$rc" -eq 137 ] || [ "$rc" -eq 124 ]; then
            what=$([ "$rc" -eq 124 ] && echo TIMEOUT || echo KILLED)
            echo "END $what rc=$rc $(date -Is)" >> "$log"
            echo "$what $id rc=$rc after $((t1 - t0)) s (limit $limit s) $(date -Is): continuing"
            continue 2
        fi
        if [ "$rc" -ne 0 ]; then
            echo "END rc=$rc $(date -Is)" >> "$log"
            echo "FAIL $id rc=$rc $(date -Is)"; grep -E 'verification failed|panicked|[Ee]rror|WRONG' "$log" | head -5
            echo "RUN_EXIT=$rc"; exit "$rc"
        fi
        worst=$(contention_during "$t0" "$t1"); contended=$?
        echo "busy cores (others) during, max of the covering 30 s samples: $worst" >> "$log"
        if [ "$contended" -eq 0 ] && [ "$attempt" -lt "$MAX_ATTEMPTS" ]; then
            echo "SUPERSEDED: contended, re-run $(date -Is)" >> "$log"
            mv "$log" "logs/superseded/$id.a$attempt.log"
            [ -f "reports/$id.json" ] && mv "reports/$id.json" "reports/superseded/$id.a$attempt.json"
            echo "CONTENDED $id attempt $attempt max $worst $(date -Is): re-run"
            continue
        fi
        echo "END rc=0 $(date -Is)" >> "$log"
        [ "$contended" -eq 0 ] && echo "CONTENDED_KEPT $id max $worst (attempt $attempt of $MAX_ATTEMPTS)"
        echo "DONE $id $(date -Is) $((t1 - t0)) s (est $est_min min)"
        break
    done
done < "$PLAN"
echo "END run_bench $(date -Is)"
echo "RUN_EXIT=0"
