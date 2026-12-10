# Shared by the full sweep's scripts (source it). The quiet gate of the 2026-10-02 sweep.
#
# Quiet = other processes keep < BUSY_MAX cores busy over a GATE_WINDOW-second (default 10)
# /proc/stat window (the runner is idle while it measures). Not the load average: on this
# host D-state
# `kworker/*+rcu_gp` threads hold the 1-min load near 1.8 while using no CPU.
#
# uv's cache in the run dir, not the node's home (KERMI-1): every script that sources this
# file runs its Python through `uv run`.
export UV_CACHE_DIR="$W/cache/uv"
# DEADLINE (a unix time, in the run dir) is the budget (set after the prescreen from the plan estimate; README); 0 or absent = none.
fits() { # fits <minutes>: whether work of that length (x 1.2, for estimate error) ends
          # before the deadline
    local d; d=$(cat "$W/DEADLINE" 2>/dev/null || echo 0)
    [ "$d" -eq 0 ] || awk -v n="$(date +%s)" -v e="$1" -v d="$d" 'BEGIN {exit !(n + 1.2 * e * 60 <= d)}'
}
BUSY_MAX=${BUSY_MAX:-1.5}  # idle desktop baseline ~0.85 (loom, sway, Claude)
busy_cores() {
    local a b
    a=$(awk '/^cpu / {print $2+$3+$4+$5+$6+$7+$8+$9, $5+$6}' /proc/stat)
    sleep "${GATE_WINDOW:-10}"
    b=$(awk '/^cpu / {print $2+$3+$4+$5+$6+$7+$8+$9, $5+$6}' /proc/stat)
    awk -v a="$a" -v b="$b" -v n="$(nproc)" 'BEGIN {
        split(a, x, " "); split(b, y, " ");
        printf "%.2f", n * (1 - (y[2] - x[2]) / (y[1] - x[1])) }'
}
# Another session's timed kermit run (any run dir but this one) also closes the gate:
# both gates would otherwise see one busy core (< BUSY_MAX) and run at once.
# Anchored on argv[0], so shells whose command lines merely mention a binary don't match.
other_timing_run() {
    pgrep -af "^[^ ]*kermit-bench-runs/[^/ ]+/bin/kermit" | grep -v "kermit-bench-runs/$(basename "$W")/" | head -1
}
# Contention (the user, 2026-10-08 09:50: "pause yourself"). Other sessions' builds come in
# bursts, so a 5 s window alone lets a step start in a lull and run into the next burst
# (9 contended steps, 09:11-09:47). The gate therefore also wants the host sampler's last
# HISTORY_S seconds free of contended samples, and run_bench.sh checks each step against the
# samples that cover it, re-running a contended one. Contended = a 30 s sample with
# busy_others > CONTENDED_MAX, the analysis's mark (the 2026-10-02 sweep's).
SAMPLES=$W/logs/host-samples.tsv
CONTENDED_MAX=${CONTENDED_MAX:-2.5}
HISTORY_S=${HISTORY_S:-120}
recent_contention() { # prints the highest busy_others of the last HISTORY_S s, if it is contended
    awk -F'\t' -v now="$(date +%s)" -v h="$HISTORY_S" -v m="$CONTENDED_MAX" \
        'NR > 1 && $1 > now - h && $4 > m && $4 > x {x = $4} END {if (x) print x}' "$SAMPLES" 2>/dev/null
}
contention_during() { # contention_during <t0> <t1> (unix s): waits (<= 75 s) for a sample that
    # covers t1, prints the highest busy_others of the samples covering [t0, t1], and
    # succeeds if that is contended. A sample stamped ts covers about [ts - 30, ts].
    local i
    for i in $(seq 75); do
        awk -F'\t' -v t="$2" 'NR > 1 && $1 >= t {f = 1} END {exit !f}' "$SAMPLES" 2>/dev/null && break
        sleep 1
    done
    awk -F'\t' -v a="$1" -v b="$2" -v m="$CONTENDED_MAX" '
        NR > 1 && $1 > a && $1 - 30 < b {n++; if ($4 > x) x = $4}
        END {if (!n) {print "no-sample"; exit 1} printf "%.2f\n", x; exit !(x > m)}' "$SAMPLES"
}
wait_quiet() {
    local waited=0 busy other recent
    while busy=$(busy_cores); other=$(other_timing_run); recent=$(recent_contention)
        [ -n "$other" ] || [ -n "$recent" ] || awk -v b="$busy" -v m="$BUSY_MAX" 'BEGIN {exit !(b >= m)}'; do
        if (( waited % 300 == 0 )); then
            echo "WAIT $(date -Is) busy_cores $busy${recent:+ contended-in-last-${HISTORY_S}s $recent} load $(cut -d' ' -f1-3 /proc/loadavg) top: $(ps -eo pcpu,comm --sort=-pcpu --no-headers | head -3 | xargs)${other:+ other-run: ${other:0:120}}"
        fi
        waited=$((waited + ${GATE_WINDOW:-10}))
    done
    QUIET_BUSY=$busy
}

# The placement of a step (pin.sh), from its flags and benchmark (the pilot, 2026-11-10: the
# benchmark node has two sockets). A parallel or presized build on N threads runs on one
# socket for N <= 4, on every physical core for N <= 8 and on every logical CPU above that;
# the H2O 1e9 scale probe may spill to the second node; everything else (radix:K builds on
# one thread, DuckDB on one thread) runs serial, on node 0.
placement_for() { # placement_for <flags> <bench>
    local n
    n=$(grep -oE '(parallel|presized):[0-9]+' <<< "$1" | head -1 | cut -d: -f2)
    if [ -n "$n" ]; then
        if [ "$n" -le 4 ]; then echo socket; elif [ "$n" -le 8 ]; then echo both; else echo all; fi
    elif [[ "$2" == sw-h2o-1e9* ]]; then
        echo preferred
    else
        echo serial
    fi
}
