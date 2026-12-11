#!/usr/bin/env bash
# Release build of COMMIT for the sweep, in two steps:
# - `git archive` of COMMIT into src/ (KERMIT_WORKSPACE), which the build compiles;
# - a build in an EMPTY CARGO_TARGET_DIR. A shared one let cargo reuse another commit's
#   artifacts in the #107 A/B, because git archive dates files at the commit time.
# The dev shell is src/'s own flake (path:), so the toolchain is exactly COMMIT's pin.
# With the external engines (the user, 2026-11-05: option A, every engine pair measured), the
# binary is built with `engine-duckdb,engine-nemo`. engine-duckdb links the dev shell's
# Nix libduckdb (DUCKDB_LIB_DIR; kermit/build.rs writes its rpath), never the bundled C++
# build, so the library must outlive the sweep: it gets a GC root in logs/.
#
# The pilot (2026-11-10) builds on the benchmark node: src/ ships in the run dir (the
# archive was made on the dev host), so the build reads no repository, and a binary built
# here would carry a store path for libduckdb that the node lacks. It uses BUILD_JOBS cores
# (default 8, the node's physical cores).
#
#   scripts/build.sh > logs/build.log 2>&1
set -u
W=$(cd "$(dirname "$0")/.." && pwd)
FULL=$(cat "$W/COMMIT")
SHA=${FULL:0:7}
export CARGO_TARGET_DIR=$W/target-build CARGO_BUILD_JOBS=${BUILD_JOBS:-8}
# Cargo's downloads in the run dir, not the node's home (KERMI-1). CARGO_HOME is seeded from
# ~/.cargo's registry and git checkouts, which the user kept on the node for this, so the
# build fetches only what they lack. `.seeded` is written once every copy has finished, so a
# copy that failed partway is completed (copied over) on the next run rather than kept.
# Copied, never moved: ~/.cargo stays.
export CARGO_HOME="$W/cache/cargo"
if [ ! -e "$CARGO_HOME/.seeded" ]; then
    mkdir -p "$CARGO_HOME"
    for d in registry git; do
        if [ -d "$HOME/.cargo/$d" ]; then
            cp -a "$HOME/.cargo/$d" "$CARGO_HOME/" || { echo "seeding CARGO_HOME from ~/.cargo/$d failed"; exit 1; }
        fi
    done
    touch "$CARGO_HOME/.seeded"
    echo "CARGO_HOME $CARGO_HOME seeded: $(ls "$CARGO_HOME" | tr '\n' ' ')"
fi
[ -e "$CARGO_TARGET_DIR" ] && { echo "target dir exists; refusing"; exit 1; }
[ -e "$W/bin/kermit-$SHA" ] && { echo "bin/kermit-$SHA exists; refusing"; exit 1; }
[ "$(cat "$W/src/.sweep-commit" 2>/dev/null)" = "$FULL" ] \
    || { echo "src/ is not the archive of $FULL (make it on the dev host: git archive); refusing"; exit 1; }
echo "BUILD $SHA $(date -Is)"
FEATURES=engine-duckdb,engine-nemo
echo "FEATURES $FEATURES"
nix develop "path:$W/src" --command bash -c "cd '$W/src' && rustc --version && nice -n 10 cargo build --release -p kermit --features $FEATURES 2>&1 | grep -E '^ *(Compiling kermit|Finished|error)'" || exit 1
cp "$CARGO_TARGET_DIR/release/kermit" "$W/bin/kermit-$SHA" || exit 1
sha256sum "$W/bin/kermit-$SHA"
LIB=$(ldd "$W/bin/kermit-$SHA" | awk '/libduckdb/ {print $3}')
[ -n "$LIB" ] && [ -e "$LIB" ] || { echo "libduckdb not resolved: $(ldd "$W/bin/kermit-$SHA" | grep duckdb)"; exit 1; }
nix-store --add-root "$W/logs/libduckdb-$SHA.gcroot" --realise "$(echo "$LIB" | cut -d/ -f1-4)" > /dev/null || exit 1
echo "LIBDUCKDB $LIB (GC root logs/libduckdb-$SHA.gcroot)"
echo "BUILD_EXIT=0 $(date -Is)"
