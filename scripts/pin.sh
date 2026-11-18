#!/usr/bin/env bash
# CPU and memory placement of one step (the benchmark node, 2026-11-10: two sockets of four
# cores, hyperthreading on, 384 GiB per NUMA node).
#
#   scripts/pin.sh <placement> <command> [args...]     runs the command placed
#   scripts/pin.sh describe <placement>                prints the placement's numactl line
#
# Placements (lib.sh `placement_for` picks one from a step's flags):
#   serial     one hyperthread of each core of node 0, memory bound to node 0. Every step
#              that is not a parallel build: the join is serial, and a single node keeps
#              each access local and the same from step to step.
#   socket     the same CPUs and memory: a parallel build on N <= 4 threads, one per core.
#   both       one hyperthread of every core on both nodes, memory interleaved: N = 8.
#   all        every logical CPU, memory interleaved: N = 16 (hyperthreads).
#   preferred  serial's CPUs, memory preferred on node 0 but allowed to spill to node 1:
#              the scale probes of inputs that may outgrow one node (H2O 1e9).
# Children inherit both the CPU mask and the memory policy, so pinning the probe wrapper
# pins the binary it runs.
#
# On a one-node host without numactl (the dev host) the CPU mask is applied with taskset and
# the memory policy is moot. On a host with more than one node, numactl is required: an
# unpinned step would be a different measurement, so the step fails instead.
set -euo pipefail

# One CPU per core: the lowest-numbered logical CPU of each (node, core), from lscpu.
first_siblings() { # first_siblings <node|all>
    lscpu -p=CPU,CORE,NODE | awk -F, -v want="$1" '
        /^#/ {next}
        { node = ($3 == "" ? 0 : $3) }
        want != "all" && node != want {next}
        !(($2) in seen) {seen[$2] = 1; cpus = cpus (cpus ? "," : "") $1}
        END {print cpus}'
}
nodes() { lscpu -p=NODE | grep -v '^#' | sort -u | grep -c . ; }

numactl_args() { # numactl_args <placement>
    case "$1" in
        serial | socket) echo "--physcpubind=$(first_siblings 0) --membind=0" ;;
        both) echo "--physcpubind=$(first_siblings all) --interleave=all" ;;
        all) echo "--all --interleave=all" ;;
        preferred) echo "--physcpubind=$(first_siblings 0) --preferred=0" ;;
        *) echo "pin.sh: unknown placement '$1'" >&2; return 2 ;;
    esac
}
cpus_of() { # the CPU list taskset gets on a host without numactl
    case "$1" in
        serial | socket | preferred) first_siblings 0 ;;
        both) first_siblings all ;;
        all) lscpu -p=CPU | grep -v '^#' | paste -sd, ;;
        *) echo "pin.sh: unknown placement '$1'" >&2; return 2 ;;
    esac
}

if [ "$1" = describe ]; then
    if command -v numactl > /dev/null; then echo "numactl $(numactl_args "$2")"
    else echo "taskset -c $(cpus_of "$2") (no numactl; $(nodes) NUMA node(s))"; fi
    exit 0
fi
placement=$1; shift
case "$placement" in serial | socket | both | all | preferred) ;;
    *) echo "pin.sh: unknown placement '$placement'" >&2; exit 2 ;; esac
if command -v numactl > /dev/null; then
    # shellcheck disable=SC2046  # the argument list is split on purpose
    exec numactl $(numactl_args "$placement") "$@"
fi
if [ "$(nodes)" -gt 1 ]; then
    echo "pin.sh: $(nodes) NUMA nodes and no numactl on PATH; refusing to run unplaced" >&2
    exit 2
fi
exec taskset -c "$(cpus_of "$placement")" "$@"
