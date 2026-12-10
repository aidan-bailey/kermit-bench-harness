#!/usr/bin/env bash
# Generates the pilot's scale-up candidates (sweep.SCALE) on the benchmark node, into
# sources/gen/. Each step is measured (scripts/measure.py: wall time, peak RSS), so the
# thesis sweep can weigh a scale's cost before choosing it.
#
#   scripts/gen_scale.sh <candidate> ...     candidates: h2o1e8 snapyt wd1000 h2o1e9
#                                             rmat24u rmat24m rmat24g
#
# - h2o1e8, h2o1e9: `bench gen h2o --scale 1e8|1e9 --tag pilot` (deterministic, no network).
# - snapyt: `bench gen snap --graph com-youtube --tag pilot` (downloads the pinned .gz).
# - wd1000: extracts sources/watdiv-upstream/watdiv.100M.tar.bz2 (checked against the
#   digest recorded when it was downloaded, 2026-11-10) and runs src/scripts/
#   watdiv-preprocess over it with the stress-1000 workload into sources/gen/
#   watdiv-1000-out/. The preprocessor runs through uvx from src/ (a git archive of
#   COMMIT), so it is COMMIT's translator.
# - rmat24u, rmat24m, rmat24g (the user, 2026-11-12): `bench gen rmat --scale 24` under the
#   uniform (a = b = c = 0.25), mild (0.45, 0.22, 0.22) and Graph500 (the default) skews,
#   with `triangle`, the grid YAMLs' parameters otherwise (edge factor 16, seed, shuffled).
#   About 14.7 GiB peak RSS each (docs/benchmarks/RMAT.md); Graph500's oracle takes about
#   13 h on the dev host, so it runs last.
# A candidate whose output already exists (meta.json; the preprocessor's test.1 YAML) is
# skipped, so a relaunch resumes. Exit 1 on the first failure.
set -uo pipefail
W=$(cd "$(dirname "$0")/.." && pwd)
K=$W/bin/kermit-$(cut -c1-7 "$W/COMMIT")
G=$W/sources/gen
U=$W/sources/watdiv-upstream
export KERMIT_WORKSPACE=$W/src XDG_CACHE_HOME=$W/cache
export UV_CACHE_DIR="$W/cache/uv"  # uv's cache in the run dir, as lib.sh's (KERMI-1)
cd "$W"
mkdir -p "$G"
M() { python3 -I scripts/measure.py "$@"; }

for c in "$@"; do
    echo "GEN $c $(date -Is)"
    case "$c" in
        h2o1e8 | h2o1e9)
            n=$([ "$c" = h2o1e8 ] && echo 100000000 || echo 1000000000)
            [ -f "$G/h2o-$n-pilot/meta.json" ] && { echo "GEN_SKIP $c (exists)"; continue; }
            M "gen-$c" "$K" bench gen h2o --scale "$n" --tag pilot --output-dir "$G" || exit 1 ;;
        snapyt)
            [ -f "$G/snap-com-youtube-pilot/meta.json" ] && { echo "GEN_SKIP $c (exists)"; continue; }
            M "gen-$c" "$K" bench gen snap --graph com-youtube --tag pilot --output-dir "$G" || exit 1 ;;
        wd1000)
            out=$G/watdiv-1000-out
            [ -f "$out/watdiv-stress-1000-test-1.yml" ] && { echo "GEN_SKIP $c (exists)"; continue; }
            (cd "$U" && sha256sum -c watdiv.100M.tar.bz2.sha256) || exit 1
            in=$G/watdiv-1000-in
            if [ ! -f "$in/.extracted" ]; then
                rm -rf "$in" && mkdir -p "$in"
                M "extract-$c" tar -xjf "$U/watdiv.100M.tar.bz2" -C "$in" || exit 1
                touch "$in/.extracted"
            fi
            nt=$(find "$in" -maxdepth 2 -name '*.nt' | head -1)
            [ -n "$nt" ] || { echo "no .nt in $in"; exit 1; }
            # The WatDiv driver translates every watdiv-stress-* subdir of --input, so the
            # input holds the stress-1000 workload alone, beside the data.
            ln -sfn "$U/watdiv-stress-1000" "$(dirname "$nt")/watdiv-stress-1000"
            rm -rf "$out"
            # The preprocessor's pyarrow wheel needs libstdc++.so.6, which NixOS keeps off the
            # loader's path outside a dev shell (an ImportError, 2026-12-10). The kermit binary
            # links one through its RUNPATH, so the preprocessor gets that one's directory.
            cxx=$(ldd "$K" | awk '/libstdc\+\+\.so/ {print $3}')
            [ -f "$cxx" ] || { echo "no libstdc++ in ldd $K"; exit 1; }
            M "preprocess-$c" env LD_LIBRARY_PATH="$(dirname "$cxx")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" \
                uvx --from "$W/src/scripts/watdiv-preprocess" watdiv-preprocess \
                --input "$(dirname "$nt")" --nt-name "$(basename "$nt")" --output "$out" \
                --base-url "file://$out" || exit 1
            rm -f "$nt"  # the .nt is ~14 GB and the parquet output holds what is needed
            ;;
        rmat24u | rmat24m | rmat24g)
            case "$c" in
                rmat24u) skew=uniform abc=(--a 0.25 --b 0.25 --c 0.25) ;;
                rmat24m) skew=mild abc=(--a 0.45 --b 0.22 --c 0.22) ;;
                rmat24g) skew=graph500 abc=() ;;
            esac
            [ -f "$G/rmat-24-pilot-$skew/meta.json" ] && { echo "GEN_SKIP $c (exists)"; continue; }
            M "gen-$c" "$K" bench gen rmat --scale 24 "${abc[@]}" --queries triangle \
                --tag "pilot-$skew" --output-dir "$G" || exit 1 ;;
        *) echo "unknown candidate $c"; exit 1 ;;
    esac
    echo "GEN_DONE $c $(date -Is)"
done
