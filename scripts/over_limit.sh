#!/usr/bin/env bash
# The over-limit re-run (over_limit.py; README, "The over-limit re-run"), from its own run
# dir. Each step is one side probe (probe.py) at over_limit.py's OVER_LIMIT_BYTES, behind the
# quiet gate (lib.sh), with the host sampler running, placed `preferred`: serial's CPUs, memory
# on node 0 but allowed to spill to node 1, since a kermit cell may hold the answer twice
# while it sorts. A contended step runs again under the next label (ol-a<attempt>), up to
# MAX_ATTEMPTS times; a rerun of this script skips every probe already recorded.
# Its output is logs/chain.log, ending CHAIN_EXIT like the chain's (which stops the sampler):
# 0 when every probe ran without a wrong count or a failure.
#
#   nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c sh -c 'echo 1000 > /proc/self/oom_score_adj \
#     && exec setsid nohup scripts/over_limit.sh >> logs/chain.log 2>&1 < /dev/null' & disown
set -u
W=$(cd "$(dirname "$0")/.." && pwd)
PY="uv run -q --with pyyaml python -I"
cd "$W"
source scripts/lib.sh   # wait_quiet, contention_during
K=$W/bin/kermit-$(cut -c1-7 COMMIT)
GATE_WINDOW=3
MAX_ATTEMPTS=${MAX_ATTEMPTS:-3}
PROBE_TIMEOUT=3600  # probe.py's watchdog: a materialize of 4e9 answers prints nothing for minutes
STEP_LIMIT=10800    # one step, all of it

echo "CHAIN_START $(date -Is) pid $$ (over-limit re-run)"
echo $$ > logs/chain.pid
[ -x "$K" ] || { echo "FAILED no binary $K $(date -Is)"; exit 1; }
scripts/pin.sh preferred true || { echo "FAILED pin.sh cannot place a step (numactl on PATH?) $(date -Is)"; exit 1; }
MAT_MAX=$($PY scripts/over_limit.py limit < /dev/null)
[[ $MAT_MAX =~ ^[0-9]+$ ]] || { echo "FAILED over_limit.py limit: '$MAT_MAX' $(date -Is)"; exit 1; }
mapfile -t STEPS < <($PY scripts/over_limit.py steps < /dev/null)
[ "${#STEPS[@]}" -gt 0 ] || { echo "FAILED over_limit.py steps: none $(date -Is)"; exit 1; }
setsid nohup python3 -I scripts/host_sampler.py "$W" > logs/sampler.out 2>&1 < /dev/null &
{ echo; echo "# over-limit re-run $(date -Is)"; scripts/environment.sh; } >> environment.txt 2>&1
echo "START over_limit $(date -Is) binary $(sha256sum "$K" | cut -c1-16) materialize-max-bytes $MAT_MAX steps ${#STEPS[@]}"
mkdir -p logs/steps side

bad=0
for line in "${STEPS[@]}"; do
    IFS=$'\t' read -r bench cell arm flags <<< "$line"
    if [ "$arm" = SKIP ]; then echo "SKIP $bench $cell: $flags"; continue; fi
    id=$bench-$cell
    for attempt in $(seq "$MAX_ATTEMPTS"); do
        wait_quiet
        echo "RUN $id $(date -Is) load $(cut -d' ' -f1 /proc/loadavg) busy $QUIET_BUSY attempt $attempt"
        echo "START $id $(date -Is) attempt $attempt placement preferred: $(scripts/pin.sh describe preferred)" >> "logs/steps/$id.log"
        t0=$(date +%s)
        timeout -k 30 "$STEP_LIMIT" scripts/pin.sh preferred $PY scripts/probe.py "$K" "$bench" "$cell" cost-based \
            side/probe.jsonl --label "ol-a$attempt" --arm "$arm" --arm-flags="$flags" \
            --timeout "$PROBE_TIMEOUT" --materialize-max-bytes "$MAT_MAX" >> "logs/steps/$id.log" 2>&1 < /dev/null
        rc=$?
        t1=$(date +%s)
        echo "END rc=$rc $(date -Is)" >> "logs/steps/$id.log"
        worst=$(contention_during "$t0" "$t1"); contended=$?
        echo "DONE $id rc=$rc $((t1 - t0)) s contention $worst"
        # probe.py records a timeout or a kill as a row and exits 0; 3 is a wrong count or a
        # failure, 124 this step's own timeout.
        if [ "$rc" -ne 0 ]; then bad=1; echo "FAIL $id rc=$rc (logs/steps/$id.log)"; break; fi
        if [ "$contended" -eq 0 ] && [ "$attempt" -lt "$MAX_ATTEMPTS" ]; then
            echo "CONTENDED $id: max busy_others $worst, again"; continue
        fi
        break
    done
done
echo "CHAIN_EXIT=$bad $(date -Is)"
