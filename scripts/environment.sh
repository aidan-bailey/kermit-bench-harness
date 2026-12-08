#!/usr/bin/env bash
# Provenance block for environment.txt, written by the chain before the prescreen. The
# pilot's (2026-11-10) records the benchmark node's topology and placement too, and reads
# nothing outside the run dir (no git: src/ is the archive, src/.sweep-commit its commit).
W=$(cd "$(dirname "$0")/.." && pwd)
SHA=$(cat "$W/COMMIT")
K=$W/bin/kermit-${SHA:0:7}
cpuf() { cat "/sys/devices/system/cpu/$1" 2>/dev/null; }
echo "date: $(date -Is)"
echo "run: $(basename "$W")$([ -f "$W/PILOT" ] && echo ' (PILOT: dress rehearsal; preliminary numbers only)')"
echo "host: $(hostname) ($(. /etc/os-release 2>/dev/null; echo "$PRETTY_NAME"))"
echo "commit: $SHA (src/ is its git archive: $(cat "$W/src/.sweep-commit"))"
echo "binary: $(sha256sum "$K" | cut -d' ' -f1) bin/kermit-${SHA:0:7}, built $(grep -m1 '^BUILD ' "$W/logs/build.log" | cut -d' ' -f3) by scripts/build.sh (nix develop path:src, cargo build --release -p kermit; jemalloc, the default feature, and $(grep -m1 '^FEATURES ' "$W/logs/build.log" | cut -d' ' -f2))"
echo "libduckdb (engine-duckdb): $(ldd "$K" | awk '/libduckdb/ {print $3}'); built against $(grep -m1 '^LIBDUCKDB ' "$W/logs/build.log" | cut -d' ' -f2-)"
echo "rustc: $(grep -m1 '^rustc ' "$W/logs/build.log")"
echo "caches (XDG_CACHE_HOME): $W/cache, derived benchmarks written by scripts/stage.py from sources/ (sources/README.md) and oxford/"
echo "criterion home: $W/criterion"
echo "memory cap (chain scope): $(systemctl --user show -p MemoryMax "$(sed 's#.*/##' /proc/self/cgroup)" 2>/dev/null) in $(sed 's#^0::##' /proc/self/cgroup); oom_score_adj $(cat /proc/self/oom_score_adj) (1000 = the chain's steps are the kernel OOM killer's first choice)"
echo "kernel: $(uname -r)"
lsf() { lscpu | awk -F': +' -v k="$1" '$1 == k {print $2}'; }
echo "cpu: $(lsf 'Model name'), $(lsf 'Socket(s)') socket(s), $(lsf 'Core(s) per socket') cores per socket, $(lsf 'Thread(s) per core') threads per core, $(nproc) logical CPUs"
echo "L3: $(lsf 'L3 cache')"
echo "numa: $(lscpu | awk -F': +' '/^NUMA node[0-9]+ CPU/ {printf "%s%s=%s", sep, $1, $2; sep="; "}')"
if command -v numactl > /dev/null; then
    echo "numactl --hardware:"; numactl --hardware | sed 's/^/  /'
else
    echo "numactl: not on PATH"
fi
echo "placements (pin.sh):"
for p in serial socket both all preferred; do echo "  $p: $("$W/scripts/pin.sh" describe $p)"; done
echo "cpufreq driver: $(cpuf cpu0/cpufreq/scaling_driver); intel_pstate status $(cpuf intel_pstate/status), no_turbo $(cpuf intel_pstate/no_turbo) (1 = turbo off); amd_pstate status $(cpuf amd_pstate/status); boost $(cpuf cpufreq/boost) (1 = on)"
echo "governor (all cpus): $(cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor 2>/dev/null | sort | uniq -c | xargs)"
echo "EPP (all cpus): $(cat /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference 2>/dev/null | sort | uniq -c | xargs)"
echo "mem: $(free -g | awk '/^Mem/ {print $2" GiB total, "$7" GiB available"}'), swap $(free -g | awk '/^Swap/ {print $2" GiB, "$3" GiB used"}')"
echo "transparent hugepages: $(cat /sys/kernel/mm/transparent_hugepage/enabled 2>/dev/null)"
echo "numa balancing: $(cat /proc/sys/kernel/numa_balancing 2>/dev/null) (1 = the kernel migrates pages)"
echo "tmp: $(df -h /tmp | awk 'NR == 2 {print $1 ", " $2}')"
echo "loadavg: $(cat /proc/loadavg)"
