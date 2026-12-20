# kermit benchmark harness

The scripts that run the benchmark sweeps of [kermit](https://github.com/aidan-bailey/kermit),
the Rust platform of a Masters thesis on the Leapfrog Triejoin across data structures. From
the source datasets to verified, timed JSON reports, they drive kermit's own `kermit bench`
CLI at one pinned commit (6359b05a, the run directory's `COMMIT` file) on one benchmark node,
and `scripts/analyse.py` summarises the reports. Only the harness is tracked: the datasets,
kermit's source archive, the binary and the results stay in the run directory
(`.gitignore`). Paths such as `../full-sweep-2026-10-27/` name sibling run directories on
the author's machine.

The rest of this file is the run's notebook, so its decisions are dated and attributed
("the user" is the thesis author). Tests: `uv run --with pytest --with pyyaml pytest
scripts/tests` from the run directory.

Licensed under either of [Apache-2.0](LICENSE-APACHE.txt) or [MIT](LICENSE-MIT.txt) at your
option, as kermit is.

# Pilot sweep, prepared 2026-11-10, launched 2026-12-08

The dress rehearsal for the thesis sweep, to run on the **benchmark node**: a machine with
2 × quad-core Intel Xeon E5-2637 v4 @ 3.5 GHz (Broadwell-EP, 15 MB L3 per socket),
hyperthreading on (16 logical CPUs), 768 GiB of RAM (384 GiB per NUMA node), and NixOS
26.11 (2026-12-08; 25.05 when first described), booked for exclusive use. Its wall-clock
budget is not known yet.

**Status: running on the benchmark node since 2026-12-08** (below, "The pilot on the node").
The harness is the prepared sweep's (`../full-sweep-2026-10-27/`, see its README for the
design), made portable and extended (below). It was validated end to end on the dev host in
a scratch copy (Validation, below).

## What the pilot is for (the user, 2026-11-10)

Two sweeps: this pilot, then the thesis sweep. The user's decisions:
1. **Commit:** 6359b05a, the freeze candidate (the user, 2026-11-18, moving it from b912016f,
   which had moved from d8e9d9d2 on 2026-11-12 to rehearse R-MAT). It gives the binary hash
   join its own cost-based join order (`--join-order`), and it carries LSQB. The pilot now
   rehearses the binary the thesis sweep runs; the thesis sweep gets a short smoke run only
   for what lands between the pilot and the freeze.
2. **Size:** a dress rehearsal (12–24 h estimated), not a prescreen alone.
3. **Scale-up candidates:** generated and probed in the pilot, so the thesis sweep's scales
   are chosen from measurements: WatDiv 1000 (upstream `watdiv.100M`), H2O 1e8, SNAP
   `com-youtube`, R-MAT scale 24 (uniform and mild; the user, 2026-11-12), and H2O 1e9 and
   R-MAT scale 24 Graph500 last and optional.
5. **R-MAT (the user, 2026-11-12):** the nine committed grid YAMLs join every stage as the
   workload `rmat`, the scale and skew workload that supersedes Oxford, under the harness's
   own rule: a query is in a Criterion set when its build and count take at most 10 s on
   every cell, else in the side set (verified single runs), and the binary hash join's sets
   are drawn from the shared ones by the same test. Its prescreen watchdog is 900 s instead
   of 300 s (`sweep.RMAT_TIMEOUT_S`), so `clique4` of `rmat-graph500-s14` (131-209 s per
   cell on the dev host) survives the node's slower cores. 3 replicates in the thesis sweep
   (`make_plan.py` `REPS`), with the levels arm (`al` since 2026-12-10), and since 2026-11-17 the paper unit and
   the paper's ablation (item 6).
4. **Reporting:** the pilot's probe results (verified single runs) may appear in the thesis
   as a **preliminary** appendix, labelled as pilot data. Its Criterion numbers (one
   replicate, 10 samples) are calibration only. `environment.txt` and every report path are
   under this run dir, and `environment.txt` opens with the PILOT marker.
6. **The paper unit (the user, 2026-11-17):** the closest-to-paper HashTrie configuration
   (Freitag et al., VLDB 2020, and TUM-I2082), which no arm ran before: every arm changes
   one knob from kermit's default, while the paper's own ablation starts from every
   optimisation on. `sweep.PAPER` (arm `pp16`, guard `paper16`; the pilot's `pp8`, `paper8`):
   `--ds-layout-pruning on --ds-layout-expansion lazy --ds-layout-levels keys --ds-config
   root-capacity=tuples,child-capacity=tuples,load-factor=0.8 --ds-build
   hash-trie=presized:16`, SipHash kept (the paper names no hash function), so it differs
   from the default by the paper's optimisations alone.
   - It runs on the hash cell of every workload, cost-based, in every replicate its
     workload runs, and has a guard on every benchmark.
   - Its build runs on `sweep.PAPER_THREADS` = 16 threads, every logical CPU (placement
     `all`), from this pilot's thread curve (2026-12-10; the pilot ran 8, placement `both`).
     Compare its `build` with `p8` and `ps8` only.
   - On R-MAT, the sweep's random graphs, the paper's ablation (`sweep.PAPER_ABLATION`, the
     shape of TUM-I2082's Table 6) adds `pp16-le` (lazy expansion off) and `pp16-le-sp`
     (pruning off as well). The table's last step, partitioning off, is left out: kermit
     has no unpartitioned parallel build, so it would also drop the threads.
   - `end-to-end` is measured on the units with lazy expansion (`lz`, `pp16`) and on the
     ablation's steps (`sweep.E2E_GUARDS`), since lazy expansion moves child building out
     of `build` into `iteration`. `analyse.py` compares them with the engine phase's `e2e`
     unit (the default Layouts), and the ablation's steps with `pp16`.

## Tiers (the user, 2026-11-18)

The design is kermit's `docs/specs/2026-11-18-thesis-sweep-tiers-design.md`. Every unit of
the sweep has a tier (`sweep.unit_tier`), and `chain.sh` runs the tiers in order, each with
its own prescreen, query selection and plan, so a cut by the deadline leaves every earlier
tier complete:
- **Tier 1:** the four cells on R-MAT (the nine grid points), WatDiv, JOB and H2O 1e7 (both
  orders) and `triangle`; the `e2e` unit; the K sweep; the paper unit `pp16`; Nemo and the
  `mat` units on R-MAT, WatDiv and H2O; replicate 1.
- **Tier 2:** replicates 2-3 of R-MAT and WatDiv; DuckDB on the tier-1 workloads; Nemo on
  JOB; the paper's ablation; the `al` arm (`all` levels) everywhere; H2O's `p8` and `ps8` (the paper unit's build
  comparators); LUBM and SNAP; the H2O 1e8 and R-MAT scale-24 probes and the thread curve;
  WatDiv under `cardinality` (single runs, `prescreen/cardinality.jsonl`).
- **Tier 3:** the single-setting arms; Oxford; the engines on LUBM, SNAP and Oxford; LSQB
  SF 0.1, 1 and 10 (the four cells and `e2e`); SNAP com-youtube, WatDiv 1000, H2O 1e9 and
  R-MAT scale-24 Graph500.

**The K sweep** (`ksweep.py`) tests H5's queries-per-build clause where it can hold: on each
tier-1 Criterion query where one cell builds and another iterates faster (each by 20 % in
the prescreen's single runs), it predicts the crossover K* = Δbuild / Δiteration, keeps
1 < K* <= 256, picks at most three queries per workload (one in the pilot) spread over K*,
links R-MAT picks across their skew's scales, and runs `end-to-end --queries-per-build K` at
K = 1 and the powers of two within 4x of K*. `analyse.py` prints the measured crossover
against both predictions, and the pairs where one cell won both phases. It flags three
cases and gives them no K^/K* ratio: the roles flipped in the medians, a ratio that rises
through 1, and a ratio that passes 1 more than once.

**Files per tier:** `queries-t<N>.json` (a tier never moves a set a lower tier timed:
`select_queries.py` exits 4 instead), `ksweep.json` (tier 1; `make_plan.py` stops without
it), `plan-t1.tsv`, `plan-t2.tsv` (replicate 2, then the once-only units), `plan-t2r3.tsv`
(replicate 3), `plan-t3.tsv`, `logs/prescreen-t<N>.out`, `logs/select-t<N>.out`,
`logs/review-<part>.out`, `logs/run_bench-<part>.out`. Step ids start with their part
(`t1_0001-…`). K-sweep steps that `make_plan.py` leaves out (estimated over 40 min) are listed
in `ksweep-dropped-<part>.tsv`, which `review.py` reports. A relaunch keeps each part's previous
`logs/run_bench-<part>.out` as `logs/run_bench-<part>.out.prev`. The scale stages leave
`logs/scale-done-<candidate>` when they finish and `logs/scale-failed-<candidate>` when they
fail; the thread curve's files are `plan-threads.tsv` and `logs/run_bench-threads.out`.

**The deadline.** Within a tier, a step that does not fit is skipped and shorter ones may
still run. Tier 1 always starts. A later tier starts only when this launch has cut nothing
so far, and when its prescreen, estimated from the pilot's (`pilot-prescreen/`), fits, unless
its `queries-t<N>.json` already exists (its prescreen ran in an earlier launch, so the
estimate is skipped); otherwise the chain prints `TIER_CUT N` and ends. A step or scale
stage that the deadline skipped, or that was interrupted, cuts. A step that ended `KILLED`
or `TIMEOUT` in an earlier launch is retried on a relaunch when it fits, and a deadline skip
of it cuts nothing. A scale stage that failed in an earlier launch
(`logs/scale-failed-<candidate>`) is retried when it fits and cuts nothing when it does not;
one finished in an earlier launch (`logs/scale-done-<candidate>`) is not redone. The thread
curve is one such stage: a step of it that ended `KILLED` or `TIMEOUT` counts as done, so
once `logs/scale-done-h2o1e8` exists it is not retried, unlike a plan part's steps. Each tier
ends with `TIER_DONE N cut=<0|1>`. **The thesis sweep needs a `DEADLINE` written by hand** (a
unix time, or `0` for none): `review.py` refuses to guess one, exits 3 without it, and the
chain stops at that part's review, before its run. `HOLD-t<N>` pauses before tier N (up to a
day; the gate is taken after the hold), and `chain.sh` skips that wait when a cut is already
certain.

## What it runs

`scripts/chain.sh`, unattended, each stage resumable:
1. **Environment** (`environment.txt`): the commit, the binary, the CPU topology, NUMA,
   every placement's `numactl` line, frequency settings, NUMA balancing.
2. **Per tier N = 1, 2, 3** (above):
   - the opt-in `HOLD-t<N>`, then the gate;
   - **prescreen** (`prescreen.sh N`): the tier's probes from `sweep.py probes --tier N`,
     all verified (`prescreen/probe.jsonl`; WatDiv's cardinality probes in
     `prescreen/cardinality.jsonl`). The appendix's rows come from here;
   - **query sets** (`select_queries.py --tier N`): the sweep's rule, then the pilot trim
     (`PILOT`: at most three Criterion queries per set, by cost, and one side query); at
     tier 1 also the K sweep (`ksweep.json`);
   - **plan, review and timed run** per part (`make_plan.py --part`, `review.py`,
     `run_bench.sh`), every step placed by `pin.sh`;
   - tier 2 between `t2` and `t2r3`, and tier 3 after `t3`: the **scale stages**, each
     generated (skipped when its output exists), staged and probed (`gen_scale.sh`,
     `stage.py scale`, `scale_probe.sh`), and after H2O 1e8 the **thread curve**
     (`make_plan.py threads`: TreeTrie `parallel:N`, HashTrie `parallel:N` and `presized:N`
     at N = 1, 2, 4, 8, 16 beside the serial builds, `build space`). A failure prints
     `SCALE_FAILED` and the chain goes on.
3. **`check_scale.py`** (`logs/check_scale.out`): what each scale candidate cost to generate
   and probe, and WatDiv 1000's counts checked cell against DuckDB.

The pilot (`PILOT`) runs every tier once (replicate 1, Criterion 10 samples, `DEADLINE` 0),
so each tier's cost is measured on the node.

## Placement (`scripts/pin.sh`, `lib.sh` `placement_for`)

| Placement | Used for | CPUs | Memory |
|---|---|---|---|
| `serial` | every step that is not a parallel build | one hyperthread per core of node 0 (4) | bound to node 0 |
| `socket` | `parallel:N` / `presized:N`, N ≤ 4 | the same 4 | bound to node 0 |
| `both` | N = 8 | one hyperthread per core, both nodes (8) | interleaved |
| `all` | N = 16 | all 16 logical CPUs | interleaved |
| `preferred` | the H2O 1e9 scale probe | node 0's 4 | node 0, spilling to node 1 |

A step bound to node 0 has 384 GiB; a larger one is OOM-killed there and recorded `killed`.
On a host with more than one node, `pin.sh` refuses to run without `numactl` on PATH.

## Launch, on the node

1. **Copy the run dir** (about 12 GB: `sources/` 11.7 GB, of it JOB 9.1 GB, R-MAT's grid
   1.1 GB and the `watdiv.100M` tarball 630 MB):

       rsync -aH --info=progress2 kermit-bench-runs/pilot-2026-11-10 <node>:<dir>/

   `-H` keeps the hard links inside `sources/`.
2. **Host settings,** as root, recorded by `environment.txt` either way: the `performance`
   governor; turbo off (`echo 1 > /sys/devices/system/cpu/intel_pstate/no_turbo`) if the
   node allows it; NUMA balancing off (`sysctl kernel.numa_balancing=0`), so the kernel does
   not move pages under a measured step. `loginctl enable-linger <user>` keeps the user
   systemd manager, and so the chain's scope, alive after logout.
   **On the benchmark node (2026-12-08) there is no root,** and the node is a university's: change
   nothing that persists, linger included. The settings stay as found (`schedutil`, turbo
   on, NUMA balancing on; `environment.txt` records them), and the chain runs without the
   user scope (step 4). Lix there has flakes on already.
3. **Build** (about 5 min on 8 cores; needs flakes enabled):

       cd <dir>/pilot-2026-11-10 && scripts/build.sh > logs/build.log 2>&1

4. **Run,** without linger (the benchmark node):

       nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c sh -c 'echo 1000 > /proc/self/oom_score_adj \
         && exec setsid nohup scripts/chain.sh >> logs/chain.log 2>&1 < /dev/null' & disown

   A `systemd-run --user` scope would die with the user manager at the last logout. The chain
   outlives it because logind there does not kill user processes (`KillUserProcesses=no`).
   There is no cap for the whole chain: `numactl --membind=0` holds every serial and socket
   step to node 0's 384 GiB, and `oom_score_adj` 1000, which every step inherits, makes a
   step the kernel OOM killer's first choice should an interleaved one exhaust the node. The
   kill is a SIGKILL, recorded `killed` as under the cap. Where linger is on, the scope adds
   that cap:

       nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c \
         setsid nohup systemd-run --user --scope -p MemoryMax=640G -p MemorySwapMax=0 \
           -p OOMPolicy=continue scripts/chain.sh >> logs/chain.log 2>&1 < /dev/null & disown

   `MemoryMax=640G` leaves the node 128 GiB. `OOMPolicy=continue` matters (chain.sh).
   The node needs network access for uv (pyyaml, the preprocessor's dependencies) and for
   SNAP's `com-youtube` download.
   The chain's plan, review and run logs are per part (`plan-<part>.tsv`,
   `logs/review-<part>.out`, `logs/run_bench-<part>.out`; see "Tiers").
- **Progress:** `logs/chain.log` (stages; `TIER N`, `TIER_CUT N`, `TIER_DONE N cut=<0|1>`;
  `CHAIN_EXIT=0` or `FAILED <stage>`; `SCALE_FAILED` lines), `logs/prescreen-t<N>.out`
  (appended per launch since 2026-12-08), `logs/run_bench-<part>.out`
  (`logs/run_bench-threads.out` for the thread curve), `logs/gen_scale.out`,
  `logs/scale_probe.out`.
- **Watch:** `kill -0 $(cat logs/chain.pid)`. **Stop:** signal the chain's whole session,
  then the host sampler, which runs in a session of its own and stops only on `CHAIN_EXIT`
  or `FAILED`:

      pkill -TERM -s "$(cat logs/chain.pid)"; pkill -u "$(id -u)" -f "[h]ost_sampler.py $PWD"

  A group kill (`kill -- -PID`) is not enough: `run_bench.sh`'s `timeout` puts each timed
  step in a process group of its own. `probe.py` kills its `kermit` (also in a session of its
  own) on SIGTERM and exits without a row, so the interrupted probe is retried. Relaunching
  resumes.
- **Budget:** write a unix time to `DEADLINE` to impose one; the guard rereads it. Only the
  timed steps, the scale stages and the gate before tiers 2 and 3 read it: a tier's
  prescreen runs to its end, so stopping inside one takes the Stop above. Rewrite a
  `DEADLINE` that has passed before a relaunch, or every timed step is skipped.
- **Bring back:** everything but `sources/`, `cache/` and `target-build/`, for
  `analyse.py` and `check_scale.py` on the dev host, plus the staged queries in
  `cache/kermit/benchmarks/*/benchmark.yml`, from which `analyse.py` splits the cells by query
  shape (acyclic or cyclic); without them it lists those queries' shapes as unknown:

      rsync -a --exclude sources/ --exclude target-build/ --include 'cache/' \
        --include 'cache/kermit/' --include 'cache/kermit/benchmarks/' \
        --include 'cache/kermit/benchmarks/*/' --include 'cache/kermit/benchmarks/*/benchmark.yml' \
        --exclude 'cache/**' <node>:<run dir>/ <dev host run dir>/

## The pilot on the node (2026-12-08)

Times are the node's log times (UTC+1).
- **Launched** at 10:26 by README step 4, at harness 40cdc84 and kermit 6359b05a, with a
  trial `DEADLINE` of 12:00 that the user set to see the launch work. Tier 1's prescreen
  does not read `DEADLINE`, so the chain was stopped by hand at 12:00 (Stop, above), after 61
  of the tier's 285 probes. The interrupted probe left no row. **Relaunched** at 12:02 with
  `DEADLINE` 0. The relaunch re-walked the 61 probes in about 3 min, adding no row.
- **Placement**, checked on a live probe: CPUs 0-3 with memory bound to node 0 (`serial`).
  `both` ran the paper unit's `presized:8` builds.
- **Speed:** the node ran the same binary 1.8-2.4x slower than the dev host per query on
  R-MAT uniform s12 (tree cell), and 2.5x slower on WatDiv `q0005` (tree and column cells).
- **Tier 1's prescreen** ended at 18:27, all 285 probes:
  - 2,350 of 2,367 rows verified, none wrong;
  - WatDiv `q0005` timed out on the hash cell (300 s), so it was skipped on `index` and Nemo
    (the cross-cell skip rule, gone since 2026-12-10), and its `materialize` guard did the same;
  - the binary hash join timed out (900 s) on R-MAT mild s20 `triangle` and Graph500 s14
    `clique4`, under both the default arm and `materialize`;
  - Nemo skipped eight R-MAT queries over the 4 GiB materialize limit;
  - peak RSS 12.1 GiB (JOB).
  The 2026-12-08 entry in "What changed" holds what this changes for the thesis sweep.
- **Tier 1's timed run** started at 18:27: `plan-t1.tsv`, 494 steps, an estimated 728 min,
  of which 37 steps (86 min) are `both` (the paper unit's `presized:8`). DuckDB has no tier-1
  units (`unit_tier`: tier 2 or 3).
- **False contention, fixed mid-run.** `host_sampler.py` read the sweep's CPU time only at a
  window's two ends, so a step that exited inside a window read as other users' load (see the
  2026-12-08 entry in "What changed"). The `presized:8` steps `t1_0013` and `t1_0018` were each
  flagged twice with no other process on the node and ran three times, and `t1_0018` is
  `CONTENDED_KEPT`; neither result is affected. The fixed sampler replaced the running one at
  19:16 (`RESTARTED_SAMPLER` in `logs/chain.log`), between samples. This is the only script
  the pilot changed after launch. Its own cost is about 1% of one core.
- **Side steps on a 300 s watchdog, fixed mid-run.** `run_bench.sh` passes no `--timeout`
  to a side step, so `probe.py` fell back to `QUERY_TIMEOUT_S` (300 s here), where the
  prescreen had given R-MAT 900 s. R-MAT queries the prescreen verified in 380-470 s timed
  out, and the shared cells after the first then skipped them. Tier 1 lost 12 side
  measurements this way:
  - Graph500 s14 `clique4`: tree timed out (384 s in the prescreen), column and hash skipped;
  - mild s20 `triangle` under `mat`: tree timed out (379 s), column and hash skipped;
  - the index cell on uniform s20 `triangle` and mild s16 `clique4`, under both the default
    arm and `mat`, and on Graph500 s16 `triangle`;
  - Nemo on mild s20 `triangle` (389 s).
  The fix (the 2026-12-08 entry in "What changed", `sweep.watchdog_s`) was applied to the
  node's `probe.py` at 07:07 on 2026-12-09, on top of 40cdc84 (`PATCHED_PROBE` in
  `logs/chain.log`). Steps from `t1_0486` on take it.

## Setting up the thesis sweep (after the pilot)

On the node, beside the pilot's run dir (`P`), make the thesis run dir (`T`):

    mkdir "$T" && cd "$P"
    cp -a .git .gitignore README.md COMMIT scripts src groundtruth oxford "$T"/
    cp -al sources "$T"/sources          # hard links; sources/gen holds the pilot's generated scales
    cp -a prescreen "$T"/pilot-prescreen # the tier gate's prescreen estimates
    mkdir "$T"/logs "$T"/bin             # bin/ is gitignored; build.sh copies into it

No `PILOT` marker. Then, in `T`:
0. Bring `scripts/` and `README.md` to the harness's latest commit: the pilot launched at
   40cdc84, and the watchdog (`QUERY_TIMEOUT_S` 750 s) and the materialize limit
   (`MATERIALIZE_MAX_BYTES` 64 GiB) came after ("What changed", 2026-12-08). Pull the public
   repository over https (`origin` is an ssh URL the node may hold no key for), or rsync both
   from the dev host. In the pilot a query over 4 GiB recorded no materialize time, and in
   `T` it runs in full up to 64 GiB; the tier gate counts such a probe as one build, one
   count and twice the count (`sweep.pilot_row_seconds`), an estimate, not a measurement.
1. `sweep.PAPER_THREADS` is 16, set from the pilot's thread curve (2026-12-10, KERMI-1). Its
   guards are `paper16`, `paper16-le` and `paper16-le-sp`; the tier gate reads the pilot's
   rows under `paper8`, `paper8-le` and `paper8-le-sp` for them through `sweep.PILOT_ARMS`
   (an overestimate, since 16 threads built faster), so `pilot-prescreen/probe.jsonl` needs no
   renaming. A later change of `PAPER_THREADS` keeps the same mapping.
   Set `sweep.SCALE_EST_MIN` from the pilot's probe times in `$P/logs/scale_probe.out` (`T`'s
   `logs/` starts empty), and commit it too (done 2026-12-12, "What changed"). It covers the
   probes only, so a scale candidate the pilot did not generate is generated by the thesis
   sweep under that probe-only estimate. The pilot generated all seven, and `sources/gen`
   (hard-linked) holds them.
2. If the freeze commit is not the pilot's `COMMIT`: re-archive `src/` and rewrite `COMMIT` on
   the dev host (Task 12 of kermit's `docs/superpowers/plans/2026-11-18-thesis-sweep-tiers.md`),
   copy both over, and smoke-run the changed commit. `build.sh` refuses when they disagree.
3. Write `DEADLINE` (a unix time, or `0`).
4. `scripts/build.sh > logs/build.log 2>&1`, then launch as above.

## The over-limit re-run (KERMI-3, the user, 2026-12-16)

The thesis sweep kept `MATERIALIZE_MAX_BYTES` at 64 GiB throughout, so four queries whose
answers are larger recorded no `materialize`: Nemo, which counts only by materializing, ran
nothing on them, and the kermit cells' `materialize` was skipped. They are R-MAT uniform-s16
`path3` (73 GB), Oxford zipf-s6 `six-way` (146 GB), WatDiv `q0005` (167 GB) and R-MAT
graph500-s12 `path3` (160 GB). The re-run measures them once at 192 GiB
(`over_limit.OVER_LIMIT_BYTES`), as single-run side probes: Nemo's four first, then each
kermit cell's. It has a run dir of its own, so the sweep's dataset keeps one limit, and every
probe row records `materialize_max_bytes`.

- **graph500-s12 `path3` is Nemo's alone.** A kermit cell materializes into one `Tuples`
  batch, which holds at most 2^32 - 1 rows (`RowId` is `u32`), and the query has 4,989,402,276
  answers. `over_limit.py steps` lists the four skips with that reason.
- **Placement `preferred`** for every step: serial's CPUs, memory on node 0 but allowed to
  spill to node 1. A kermit cell's batch grows by doubling, and a row wider than 4 sorts into
  a second buffer, so `q0005` peaks near 330 GiB, close to node 0's 384 GiB.
- **Watchdog 3600 s** (`over_limit.sh`'s `PROBE_TIMEOUT`): a materialize of 4e9 answers prints
  nothing for minutes, past `sweep.watchdog_s`.
- **Did a step spill to node 1?** Since KERMI-5 (2026-12-20) `logs/host-samples.tsv` ends each
  30 s sample with every NUMA node's `node<N>_used_mib` (MemTotal - MemFree) and
  `node<N>_file_mib` (page cache), read from `/sys/devices/system/node/node<N>/meminfo`. Take
  the step's window from `logs/chain.log` (its `RUN` line to the next) and compare node 1's
  `used - file` inside it with the samples just before it: a rise that comes back down when
  the step ends is the step's memory on node 1, so the step spilled about that much, while a
  flat node 1 with node 0 below its 384 GiB means it stayed on node 0. Read `busy_others` in the
  same samples: another user's process can also take node 1's memory. A sample is a snapshot
  every 30 s, so a peak shorter than that can fall between two. The first thesis sweep's
  over-limit re-run (2026-12-16) predates these columns, so whether its kermit cells spilled is
  unknown.

On the node, beside the thesis run dir (`T`), make the re-run's (`O`); `scripts/` and
`README.md` come from the harness at this section's commit:

    mkdir -p "$O"/logs "$O"/bin && cd "$T"
    cp -a .gitignore README.md COMMIT scripts "$O"/
    cp -al src "$O"/src
    ln "bin/kermit-$(cut -c1-7 COMMIT)" "$O"/bin/
    cp -a logs/build.log "$O"/logs/        # environment.sh reads the build's provenance

Then, in `O`: `uv run -q --with pyyaml python -I scripts/over_limit.py stage "$T"`, which
writes `<name>-ol` (calib and the query, hard links into `T`'s `<name>-pre`), and launch:

    nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c sh -c 'echo 1000 > /proc/self/oom_score_adj \
      && exec setsid nohup scripts/over_limit.sh >> logs/chain.log 2>&1 < /dev/null' & disown

The results are `side/probe.jsonl`, labels `ol-a<attempt>`. A row's peak RSS, `max_rss_mb`, is
in MiB despite its name (`ru_maxrss` / 1024; probe.py's docstring lists every field, KERMI-6):
`over_limit.py` and `check_scale.py` print it as GiB. Bring back with the rsync under
"Launch" (Bring back), into the thesis run's sibling `<run>-overlimit` on the dev host, where
`analyse.py` finds it (`OVERLIMIT_RUN` names another dir). It prints a table per workload
after the engine tables, and Nemo's exclusions it measured say so; its single runs stay out
of every Criterion median and geomean (the user, 2026-12-16, option A).

**Outcome (2026-12-16, 13:07–16:47):** `CHAIN_EXIT=0`, 16 probes verified on their first
attempt, contention at most 0.06; graph500-s12 path3 skipped on the 4 kermit cells as planned.
Nemo materializes 2.9–3.3x faster than the best kermit cell; the kermit cells peak at
1.9–2.1x the answer's raw size (rows x variables x 8 B) and 3.9–16x Nemo's peak RSS. Their
count times match the sweep's side probes within 2% in 21 of 24 pairs (cell x query x the
sweep's `default` or `mat` arm), though the placement differs; the outliers are column on
q0005 (+5.5%, both arms) and hash on six-way against `mat` (−4.8%).

## The DuckDB re-run (KERMI-18, the user, 2026-12-20)

The thesis sweep's binary (kermit 385a47d1, report v8) charged DuckDB two costs that no kermit
cell pays (the reliability audit, KERMI-11):
- **A copy.** Its timed `build` copied every index's rows into a temporary table, which DuckDB
  does not need in order to join them.
- **Its planning.** The same `build` prepared the statement, while a kermit cell's planning is
  untimed.

On the dev host the two made DuckDB's build + iteration 4.0x what it is without them, over the
sweep's 275 shared Criterion queries (JOB 11.4x, LUBM 3.2x, WatDiv 3.0x, H2O 2.7x, Oxford
1.6x, R-MAT and SNAP 1.0x). The sweep's DuckDB ratios stand only with that caveat, which
`analyse.py` prints under each of them.

kermit 3576fcb8 (report v9) reads each index as an inlined subquery over the loaded relation,
prepares DuckDB's statement in the untimed load, and adds `planning` as an opt-in metric of
its own: a kermit cell's query from text to plan, and DuckDB preparing its statement. Neither
side's `end_to_end` holds planning; a query-in, answer-out time is `end_to_end + planning`.

The re-run measures everything the sweep compared with DuckDB again with that binary, in a run
dir of its own, so the sweep's dataset keeps one binary and one schema. **The kermit cells run
again too (the user, 2026-12-20)**, though no metric of theirs changed: the binary also
carries the Leapfrog Triejoin changes of kermit ac16897b, so the sweep's `e2e` units are not
its pair, and this way one binary stands behind both sides of every DuckDB ratio. The other
choice was planning-only steps for the cells beside the sweep's `e2e` units, which is short
but compares two binaries. The price is that the re-run's TreeTrie and ColumnTrie cells differ
from the rest of the sweep's; `analyse.py` prints each cell's `end_to_end` against the sweep's.

`duckdb_rerun.py plan` draws the steps from the sweep's plan files, so each runs the set the
sweep ran. The sets came from the sweep's prescreen and are not selected again.
- **`engines`:** on the 52 benchmarks DuckDB ran, DuckDB's Criterion steps (50) and the kermit
  cells' `e2e` units (205), each measuring `end-to-end planning`. A benchmark's units run
  together, rotated per benchmark; in the sweep DuckDB ran a tier after the tier-1 workloads'
  `e2e` units.
- **`side-engines`:** the side sets' single runs, DuckDB's (20) and the kermit cells' default
  ones on the same benchmarks (81). From v9 on `bench probe` records a single-run planning,
  `planning_s` in a probe row.
- **The scale probes** (`scale_probe.sh`) come last, so the deadline cuts them first: the
  seven candidates, on DuckDB and by default the four kermit cells (`SCALE_CELLS=` for DuckDB
  alone, `SCALE=0` for none).

Nemo, the `mat` units, the arms, the K sweep, the replicates and LSQB (which ran no engine) are
not re-run.

**Estimate:** 356 steps, 11.6 h (`engines` 8.0 h, of it DuckDB 1.1 h; `side-engines` 3.6 h, of
it DuckDB 0.8 h). These are the sweep's own estimates plus 2.8 s per query for `planning`'s
Criterion function. The sweep's timed steps ran at 0.91x their estimates, and DuckDB's are now
too high, since its steps lose the copy. The scale probes took 6.4 h in the sweep, 1.4 h of it
DuckDB's.

On the node, beside the thesis run dir (`T`), make the re-run's (`D`, `<T>-duckdb`). `COMMIT`
and `src/` come from the dev host's copy of `D`: `src/` is the `git archive` of 3576fcb8 with
`src/.sweep-commit` and the sweep's own `Cargo.lock` (no manifest changed between the two
commits, so the dependencies are the sweep's). `scripts/`, `README.md` and `.gitignore` are the
harness's at this section's commit.

    rsync -a kermit-bench-runs/thesis-2026-12-12-duckdb <node>:<dir>/     # from the dev host
    mkdir -p "$D"/logs "$D"/bin "$D"/cache && cd "$D"                     # on the node, from here on
    cp -a "$T"/cache/cargo cache/cargo     # build.sh's CARGO_HOME, as the sweep's build seeded it
    scripts/build.sh > logs/build.log 2>&1

Without `$T/cache/cargo` the build fetches its crates from crates.io. Then, inside
`nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3`:

    export UV_CACHE_DIR=$PWD/cache/uv      # as lib.sh: nothing new in the node's home
    python3 -I scripts/duckdb_rerun.py plan "$T" > plan-duckdb.tsv     # stderr: the estimate
    uv run -q --with pyyaml python -I scripts/duckdb_rerun.py stage "$T"
    scripts/duckdb_rerun_smoke.sh > logs/smoke.out 2>&1                # ends SMOKE_EXIT=0
    echo 0 > DEADLINE                      # or a unix time

`stage` writes the plan's benchmarks and the scale candidates' `<name>-pre` into `D`'s cache,
hard links to `T`'s files. The smoke runs every unit on one small benchmark through both of
the re-run's paths (`probe.py`, and `bench run -m end-to-end planning --verify`) and checks
that every row is verified at v9 and holds a planning value. Launch:

    nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c sh -c 'echo 1000 > /proc/self/oom_score_adj \
      && exec setsid nohup scripts/duckdb_rerun.sh >> logs/chain.log 2>&1 < /dev/null' & disown

Progress, watching and stopping are as under "Launch": `logs/chain.log` (`RUN_BENCH duckdb`,
`SCALE <candidate>`, `CHAIN_EXIT=0` or `FAILED`), `logs/run_bench-duckdb.out`,
`logs/scale_probe.out`. A relaunch resumes. Bring back with the rsync under "Launch" into the
thesis run's sibling `<run>-duckdb` on the dev host, where `analyse.py` finds it (`DUCKDB_RUN`
names another dir). For each workload it prints, after the engine tables:
- DuckDB's `end_to_end` over each kermit cell's, all from the re-run, without planning and
  with each side's `planning` added;
- which of the five is fastest per query, both ways;
- `planning` per unit;
- each unit's `end_to_end` against the sweep's own: DuckDB's shows what the sweep's driver
  cost it, a kermit cell's what the other binary changed.

The re-run's side rows follow the sweep's side table, and `check_scale.py`, run in `D`, reports
its scale probes. None of it joins a median or a geomean of the sweep's.

A later sweep with a v9 binary should measure `planning` in its own engine phase
(`sweep.ENGINES`, `sweep.KERMIT_ENGINE_UNITS`) and move `sweep.SCHEMA` to 9; this change leaves
them, so that the thesis sweep's plans and checks read as they ran.

## Setting up a second sweep (KERMI-19, the user, 2026-12-20)

The whole thesis sweep runs again, tiers 1-3 with their scale stages and the thread curve, all
five systems, from one binary at report v9 that holds the DuckDB fix (kermit 3576fcb8,
KERMI-18) and the Leapfrog Triejoin changes (kermit ac16897b, KERMI-17). Every thesis table
then stands on one commit. The two narrower re-runs (DuckDB's units alone, or the LFTJ cells
alone) were not taken. The first sweep's run dir (`T`) is kept on the node and on the dev host
as the record the reliability audit (KERMI-8) worked from: the second (`T2`) sits beside it and
writes nothing into it.

What the harness does differently at v9 ("What changed", 2026-12-20, KERMI-19):
- `sweep.SCHEMA` is 9, and the engine phase measures `planning` beside `end_to_end`: DuckDB's
  steps and the kermit cells' `e2e` units run `-m end-to-end planning`. Neither side's
  `end_to_end` holds planning; a query-in, answer-out time is `end_to_end + planning`.
- `analyse.py` prints, per workload, DuckDB against each cell without planning and with each
  side's added, from `T2`'s own engine phase. A v8 run (the first sweep) reads as before.
- The tier gate takes its estimates from the first sweep's prescreen, which names every arm as
  the probes do (`sweep.prescreen_minutes` looks a probe's own arm up first). On the dev host
  it gives 552, 343 and 283 min for tiers 1-3, against the first sweep's measured 566, 332
  and 273.

**The freeze commit** is `<freeze>` (the owner's decision; 3576fcb8 or later). From 385a47d1
(the first sweep's) to b2bd609e no `Cargo.toml`, `flake.lock`, `flake.nix` or
`rust-toolchain.toml` changed, so the first sweep's `Cargo.lock` and toolchain pin serve; check
again for a later freeze (`git diff --stat 385a47d1 <freeze> -- '*Cargo.toml' flake.lock flake.nix
rust-toolchain.toml`). On the dev host, in a staging dir of its own:

    git -C <kermit checkout> archive <freeze> | tar -x -C src      # src/ made empty first
    git -C <kermit checkout> rev-parse <freeze> | tee COMMIT > src/.sweep-commit
    cp <dev host copy of T>/src/Cargo.lock src/                    # Cargo.lock is not tracked

On the node, `T2` (named `<run dir>`, the owner's choice) beside `T`:

    mkdir -p "$T2"/logs "$T2"/bin "$T2"/cache && cd "$T"
    cp -a groundtruth oxford "$T2"/
    cp -al sources "$T2"/sources            # hard links; sources/gen holds the generated scales
    cp -a prescreen "$T2"/pilot-prescreen   # the tier gate's estimates, read by exact arm
    cp -a cache/cargo "$T2"/cache/cargo     # build.sh's CARGO_HOME, as the first build left it

Then, from the dev host, the harness at the commit to run (its tracked tree and `.git`;
`git status` in `T2` is then clean) and the staging dir's `COMMIT` and `src/`:

    rsync -a <harness>/.git <harness>/.gitignore <harness>/README.md <harness>/scripts <node>:"$T2"/
    rsync -a <staging dir>/COMMIT <staging dir>/src <node>:"$T2"/

`cp -al`, never for files a script rewrites: Python's `write_text` truncates the inode both
links share, so a rewrite in `T2` would change `T`. `sources/` is only read (`gen_scale.sh`
skips a candidate whose output exists, and `stage.py` writes new files into `T2`'s cache), and
`prescreen` is copied. No `PILOT` marker. In `T2`, inside `nix shell nixpkgs#numactl
nixpkgs#uv nixpkgs#python3`:

    export UV_CACHE_DIR=$PWD/cache/uv       # as lib.sh: nothing new in the node's home
    scripts/build.sh > logs/build.log 2>&1  # ends BUILD_EXIT=0; links libduckdb 1.4.4
    SMOKE_FROM="$T" scripts/duckdb_rerun_smoke.sh > logs/smoke.out 2>&1   # ends SMOKE_EXIT=0
    for n in 1 2 3; do python3 -I scripts/sweep.py prescreen-minutes --tier "$n"; done
    echo 0 > DEADLINE                       # or a unix time: the booking's end less the bring-back

The smoke runs every system on Oxford uniform s1, staged in `T`'s cache (`T2`'s is empty until
its chain stages): the four kermit cells and both engines through `probe.py` (Nemo with
`--materialize`), then a kermit cell and DuckDB through `bench run -m end-to-end planning
--verify`. Every row must be verified at
v9, and all but Nemo's must hold a planning value. Launch as under "Launch", step 4, from `T2`.
Bring back with the rsync there, into a dir beside the dev host's copy of `T`; `analyse.py`
and `check_scale.py` run on it with `SWEEP_RUN` set.

## What changed from the prepared sweep

- **LUBM demoted to 1 replicate (the user, 2026-11-10),** no extra replicates 4–5, for the
  thesis sweep (the pilot runs 1 anyway). Every LUBM query's indexes fit the node's 15 MiB L3
  (largest 7.1 MiB, HashTrie; median 0.09–0.47 MiB), so its timings speak to in-cache cost
  only. It keeps its prescreen verification (the real-data optimiser check), its arms, H1's
  space and its named-query role. `make_plan.py` `REPS`.
- **Oxford demoted to 1 replicate (the user, 2026-11-10),** for the same reason (s1's indexes
  are under 1 MiB). R-MAT, the in-repo generator (landed 2026-11-12, and in this pilot), is to supersede it as the
  scale and skew workload; Oxford stays as the in-cache reference and the fallback, and is
  retired only once R-MAT's small sizes reproduce its findings.
- **H2O sorted stays:** input order is in the thesis (the user, 2026-11-10).
- **One optimiser, cost-based (the user, 2026-11-18).** `cardinality` is dropped for the
  pilot and the thesis sweep alike: `sweep.OPTS` is `["cost-based"]`, `prescreen.sh` reads
  it (`opts`), and every other script already looped over it. The shared cells' prescreen
  and their default-Layout steps run once instead of twice, and `analyse.py` no longer prints
  the cardinality / cost-based ratio. Since kermit 6359b05a, cost-based also gives the binary
  hash join its own left-deep join order (`--join-order`, `docs/optimisers/cost-based-join-order.md`);
  COMMIT has moved to 6359b05a, so the index cell runs the cost-based join order. Backup of
  the scripts before the edit: `../pilot-backups/`. The one exception is tier 2's WatDiv under
  `cardinality` (the tiers, 2026-11-18): single verified runs on the three shared cells, in
  `prescreen/cardinality.jsonl`, for the threat-to-validity paragraph on running one optimiser;
  they never shape a query set or a timed step.

- **Portable:** every source dataset is in `sources/` (`sources/README.md`); `sweep.py` and
  `stage.py` read nothing outside the run dir (Oxford's copies are checked against their
  recorded digests; their `~/.cache` originals stay on the dev host); `build.sh` reads no
  repository (`src/` ships as the archive of COMMIT, 6359b05a since 2026-11-18) and builds
  with 8 jobs;
  `environment.sh` records Intel and NUMA settings.
- **`PILOT` marker** (`sweep.PILOT`): Criterion 10 samples (`sweep.SAMPLES`, which
  `run_bench.sh` now reads), the trimmed sets, replicate 1 only, no default deadline, and
  the scale and thread phases. The thesis sweep's run dir has no marker.
- **Placement:** `pin.sh` around every prescreen probe, timed step and side probe.
- **New scripts:** `pin.sh`, `gen_scale.sh`, `scale_probe.sh`, `check_scale.py`,
  `measure.py`. `run_bench.sh` takes `PLAN`; `prescreen.sh` takes `PROBE_TIMEOUT` and can be
  sourced for its `probe()`.
- **The paper unit (2026-11-17, item 6):** `sweep.py` defines it once (`PAPER`,
  `PAPER_ABLATION`, `LAZY_GUARDS`, `E2E_GUARDS`), and every script reads it from there:
  `prescreen.sh` probes its guards after the levels guards (`all-levels` since 2026-12-10; `paper_guards`), `select_queries.py`
  estimates them with `end-to-end` and lazy's fresh build per sample, `make_plan.py` adds the
  units, and `analyse.py` prints the `end_to_end` and ablation tables. The `lz` arm's
  estimate and its new `end-to-end` follow the same sets, so the old `lz` steps change too.
- **Tiers (the user, 2026-11-18).** See "Tiers". The harness is a git repository since then
  (`scripts/`, `README.md`); the backup before the change is
  `../pilot-backups/pilot-2026-11-10-scripts-README-2026-11-18-tiers.tar`. New: `ksweep.py`,
  `scripts/tests/` (pytest for the tier table, the probes, the K arithmetic, the frozen sets,
  and `compare_plans.py`). LSQB joined as a tier-3 workload (`sources/lsqb/`). `COMMIT` moved
  to 6359b05a.
- **For the thesis sweep, from the pilot's first hours on the node (the user, 2026-12-08).**
  The pilot itself keeps running the scripts it launched with (40cdc84), except
  `host_sampler.py` since 19:16 and `probe.py`'s watchdog default since 07:07 the next day;
  see "The pilot on the node".
  - `sweep.QUERY_TIMEOUT_S` 300 → 750 s, which `prescreen.sh` now reads instead of its own
    literal 300. The node ran the same binary 1.8-2.5x slower per query than the dev host
    the 300 s was set on, so WatDiv `q0005` on the hash cell (170 s there, about 420 s here)
    timed out, and the rule that drops a query timed out on any shared cell took it out of
    WatDiv. `scale_probe.sh` keeps 300 s for WatDiv 1000, whose incoming-star templates time
    out anyway, five cells each.
  - `sweep.MATERIALIZE_MAX_BYTES` = 64 GiB, passed as `--materialize-max-bytes` to every
    `bench probe` (`probe.py`) and `bench run` (`run_bench.sh`). kermit's default, 4 GiB,
    was sized for the 30 GiB dev host. It skipped Nemo on eight R-MAT queries in the pilot's
    tier-1 prescreen (answers of 4.4-160 GB); 64 GiB admits six of them.
  - `chain.sh` appends to `logs/prescreen-t<N>.out` instead of truncating it, so a relaunch
    keeps the earlier launches' probe lines (the pilot's first launch lost its own that way).
  - `host_sampler.py` re-reads the sweep's kermit processes every second inside its 30 s
    window and adds up each pid's gain, so a step that exits inside the window loses only its
    last second. Before this it read them at the window's two ends only. An exited step then
    read as zero, and its last window counted as other users' load: 2.5-3.6 cores after a
    `presized:8` step, over `CONTENDED_MAX` (2.5), so `run_bench.sh` re-ran the step up to
    three times. That would have cost tier 1 up to about 5 h and the thread curve more. The
    pilot took this fix at 19:16 (the user, 2026-12-08). `scripts/tests/test_host_sampler.py`.
  - `probe.py`'s watchdog defaults to `sweep.watchdog_s(bench)`: `RMAT_TIMEOUT_S` for R-MAT,
    `QUERY_TIMEOUT_S` otherwise. This is the rule `prescreen.sh` and the tier gate's
    estimate already used. `run_bench.sh`'s side steps pass no `--timeout`, so they had
    `QUERY_TIMEOUT_S` alone, and one cell's timeout made the next shared cells skip the
    query. With the thesis sweep's 750 s that would still have cut off R-MAT queries
    between 750 and 900 s. The pilot took this fix on 2026-12-09 (the user).
    `test_probe_defaults_to_the_benchmarks_watchdog`.
- **For the thesis sweep, from the pilot's results (the user, 2026-12-10, KERMI-1).** The
  pilot stopped on 2026-12-10; none of this ran in it.
  - **No cross-cell skips.** `probe.py` no longer skips a query on one cell because another
    cell timed out on it, or was skipped, under the same optimiser and arm: a cell skips only
    what it has already recorded. The rule (2026-10-25) hid results: ColumnTrie was fastest on
    queries TreeTrie timed out on, and HashTrie `incremental` was never measured after
    ColumnTrie `incremental` timed out. Such cells now run to their own watchdog, which costs
    prescreen time: the tier gate counts the pilot's 31 `skipped` rows at the watchdog
    (`sweep.pilot_row_seconds`). `test_a_cell_runs_queries_another_cell_timed_out_on`,
    `test_a_pilot_row_skipped_after_another_cells_timeout_counts_at_the_watchdog`.
  - **Every HashTrie cell states its levels.** kermit's `--ds-layout-levels` default became
    `keys` (KERMI-1), so the hash cell passes `--ds-layout-levels keys` itself
    (`sweep.HASH_LEVELS`, `sweep.cell_args`) and no row depends on kermit's default; an arm
    that states its own levels (the paper unit, the new arm) replaces it, since clap refuses
    a repeated flag. `run_bench.sh` reads a step's cell arguments from `sweep.py cell-args`,
    so its copy of the table is gone. The `ky` arm (`keys`, guard `keys`) became `al`
    (`--ds-layout-levels all`, guard `all-levels`), tier 2 as before; `analyse.py`'s arm
    tables then read `all` / `keys`, the reverse of the pilot's. The tier gate estimates both
    the new default hash cell and the `all-levels` guard (through `sweep.PILOT_ARMS`) from the
    pilot's `default` hash rows, which ran all levels: an overestimate for the default cell,
    whose `keys` build is smaller, chosen because the pilot's `keys` rows cover only 60 of its
    63 benchmarks. An arm states its levels as `--ds-layout-levels X` or
    `--ds-layout-levels=X`; either replaces the cell's `keys`. The hash cell's other arms now
    run under `keys` too. `run_bench.sh` gives `sweep.py cell-args` /dev/null as stdin, like
    every command in its loop, which reads the plan on stdin.
    `test_an_arm_stating_its_levels_after_an_equals_sign_is_not_given_keys_too`,
    `test_every_python_call_in_the_plan_loop_reads_dev_null`.
  - **DuckDB at 320 GB in the scale stages.** kermit's DuckDB `memory_limit` is now a flag
    (`--engine-memory-limit`, default 8 GB, recorded as `engine_memory_limit`). At H2O 1e9
    every kermit cell scaled about 10x for 10x the rows while DuckDB's join grew 13-71x: it
    spilled. `scale_probe.sh` gives the DuckDB probe `--engine-memory-limit 320GB` (298 GiB,
    under socket 0's 384 GiB binding beside kermit's loaded relations, about 64 GiB at H2O
    1e9); the four kermit cells and the tiers keep the default.
    `test_scale_probes_raise_duckdbs_memory_limit_only`.
  - **YouTube keeps triangle and clique4** (`sweep.YOUTUBE_QUERIES`): path3 and cycle4 only
    timed out at YouTube's size. `stage.py` drops them when it stages the scale benchmark, so
    data generated with all four still stages. `test_youtube_stages_triangle_and_clique4`.
  - **`PAPER_THREADS = 16`** (the user's choice among the pilot's thread curve: presized:16
    13.6 s, presized:4 on one socket 17.5 s, presized:8 across both 20.5 s). The paper unit
    is `pp16` and runs on every logical CPU of both sockets with interleaved memory
    (placement `all`); the H2O build arms keep their own counts (`p8`, `ps8`, `r8`). The tier
    gate reads the pilot's `paper8*` rows for the `paper16*` guards (`sweep.PILOT_ARMS`).
    `test_the_paper_config_builds_on_sixteen_threads`,
    `test_the_paper_guards_read_the_pilots_eight_thread_rows`.
  - **Caches in the run dir.** `lib.sh` (so every script that runs `uv run`) and
    `gen_scale.sh` export `UV_CACHE_DIR=$W/cache/uv`, and `build.sh` exports
    `CARGO_HOME=$W/cache/cargo`, seeded once from `~/.cargo`'s registry and git checkouts
    (copied; the user kept `~/.cargo` on the node for this), so nothing new lands in the
    node's home. `.seeded` marks a finished seed, so a copy that failed partway is completed
    on the next run. `test_every_uv_and_cargo_call_keeps_its_cache_in_the_run_dir`,
    `test_build_completes_a_cargo_home_seed_that_failed_partway`.
  - **A skipped `materialize` is estimated.** A query whose prescreen probe skipped
    `materialize` at the probe's limit recorded no M, so `sweep.query_seconds` added nothing
    for it, though the sweep's 64 GiB limit runs it. When the skip note's bytes
    (`sweep.skipped_materialize_bytes`) fit `MATERIALIZE_MAX_BYTES`, M is estimated at twice
    the count time (the pilot: materialize 1.1-1.3x count, about 2x on H2O and Oxford); a
    query the sweep's limit still skips adds nothing. The thesis prescreen probes at the
    sweep's own limit, so in the timed plan this fires only on rows from a lower one; the
    tier gate applies the same M to the pilot's 4 GiB rows (`sweep.pilot_row_seconds`: B + t
    + 2t, since such a row's interval ends at the skip line and reads 0). With the skipped
    rows above, this raised the gate's estimate from the pilot's rows from 423, 361 and 163
    minutes to 624, 374 and 296 for tiers 1, 2 and 3.
    `test_a_materialize_the_probes_limit_skipped_is_estimated_at_twice_the_count`,
    `test_a_materialize_the_pilot_skipped_counts_one_build_one_count_and_twice_the_count`.
- **A side step's guard without times costs its watchdog (2026-12-11).** `select_queries.py`
  judges an arm over the Criterion set, while a `mat` side step runs every side-set query.
  So a query whose count verified on every cell and whose `materialize` guard timed out
  reached `make_plan.py`'s estimate as a row with no times, and the planner stopped with
  `KeyError: 'build_s'`: no plan, and the chain ends after that tier's prescreen. The pilot
  never met it, because the cross-cell skip rule and the 4 GiB materialize limit kept such
  queries out of the side sets; it showed in a dry run of the thesis plan over the pilot's
  rows (WatDiv q0005 on the hash cell). `make_plan.py` now keeps the query and counts
  `sweep.watchdog_s` for it: the step runs it to its watchdog again and records the timeout,
  as each cell does since 2026-12-10. The selection is unchanged.
  `test_a_side_query_whose_materialize_guard_timed_out_costs_its_watchdog`.
- **The scale estimates come from the pilot (2026-12-12, KERMI-3).** `sweep.SCALE_EST_MIN`
  had placeholders adding up to 26 h. It now takes the pilot's probe times on the node
  (`logs/scale_probe.out`, START to END) plus about 30 %, which adds up to 9.6 h. Two
  estimates also cover rules that changed after the pilot:
  - `snapyt` 75 min. The pilot took 80 min, but 25 of them were the tree cell's `path3`
    and `cycle4` timeouts, and YouTube now runs `triangle` and `clique4` only. The index
    cell's and DuckDB's `clique4` timeouts remain, at 900 s each.
  - `wd1000` 120 min. The pilot took 43 min while the tree cell's three timeouts
    (`q0017`, `q0102`, `q0321`) were skipped on the other cells. Since 2026-12-10 each
    cell runs them, so up to 60 min more at the 300 s watchdog.

  The other estimates are `h2o1e8` 20 (pilot 14), `rmat24u` 40 (28), `rmat24m` 40 (26),
  `h2o1e9` 240 (190, with DuckDB then capped at 8GB) and `rmat24g` 40 (24).
- **The K table flags a ratio that passes 1 more than once (2026-12-12, KERMI-3; the user
  chose to fix it before the thesis sweep).** `analyse.py` judged "rises through 1" from the
  first and last ratios only. So a noisy curve that fell through 1 and rose back printed K^
  and a K^/K* ratio with no flag. In the 2026-11-18 validation that was JOB 1 `1c` index/tree,
  1.74 … 1.36, 0.41, 0.94, 1.60, 1.19, which printed K^ 41.7 and 0.468.
  - `ksweep.crossings` lists each pass through 1 with its direction.
  - "Rises" is now the direction of the pass that K^ reports, which is the first.
  - A curve with more than one pass is flagged `[the ratio passes 1 N times; K^ is the
    first]` and gets no ratio.

  On the validation run's data, that row is the only line of `analyse.py`'s output that
  changes. Its test is `test_crossings_lists_each_pass_through_1_with_its_direction`.
- **The DuckDB re-run (2026-12-20, KERMI-18).** See its section above. New:
  `duckdb_rerun.py`, `duckdb_rerun.sh`, `duckdb_rerun_smoke.sh` and
  `scripts/tests/test_duckdb_rerun.py`. Changed for it:
  - `sweep.query_seconds` counts a `planning` Criterion function;
  - `probe.py` records `planning_s`, null from a binary before v9 and on Nemo;
  - `scale_probe.sh` takes `SCALE_CELLS`;
  - `analyse.py` prints the KERMI-18 caveat under the sweep's DuckDB tables and reads the
    re-run. On the thesis sweep's data its output is otherwise unchanged.
- **The second thesis sweep at v9 (2026-12-20, KERMI-19).** See "Setting up a second sweep".
  - `sweep.SCHEMA` 9; `sweep.ENGINES["duckdb"]` and `sweep.KERMIT_ENGINE_UNITS["e2e"]` are
    `end-to-end planning`, so those steps' estimates hold one `planning` function per query.
    On the first sweep's plan inputs every part plans the same 1,505 steps, the 263 engine
    steps with `planning` added: 73.2 h estimated becomes 74.4 h.
  - `sweep.prescreen_minutes` looks a probe's rows up under its own arm, then under the pilot's
    name (`PILOT_ARMS`). Through the pilot's names alone the first sweep's prescreen gave the
    paper guards no rows and `all-levels` its `keys` default's: 511, 266 and 277 min instead of
    552, 343 and 283. The pilot's prescreen still gives 624, 374 and 296.
  - `analyse.py` checks a run against the schema most of its rows have, so the first sweep
    reads at v8 with its KERMI-18 caveat (its output is unchanged), and from v9 on prints
    DuckDB against each cell with and without planning from the run's own engine phase
    (`duckdb_rerun.tables`, whose comparison with another run is now optional).
  - `duckdb_rerun.py plan` keeps a v9 sweep's `end-to-end planning` steps as they are.
  - `duckdb_rerun_smoke.sh` takes the staged benchmark from `SMOKE_FROM` and probes Nemo too.
- **The thread curve in `analyse.py` (2026-12-20, KERMI-7).** With `h2o` in `--tag` (the
  default), `analyse.py` prints the threads stage from `plan-threads.tsv`'s own steps: per build
  mode (TreeTrie and HashTrie `parallel:N`, HashTrie `presized:N`) the Criterion `build` median at
  each N against its serial unit (the default build, or `rt` for `presized:N`), and the space
  across N. Before, the KERMI-3 thread figures were read by hand from the step logs. On the
  first thesis sweep it prints TreeTrie 33.6 s serial to 13.3 s at N = 16, HashTrie
  `parallel:N` 154-94 s against 67.6 s serial, and `presized:N` 38.1-13.5 s against `rt`'s
  41.6 s, with the space the same at every N. The rest of its output is unchanged.
- **Per-node memory in the host samples (2026-12-20, KERMI-5).** `host_sampler.py` appends each
  NUMA node's used memory and page cache in MiB (`node<N>_used_mib`, `node<N>_file_mib`) to every
  sample, one read of `/sys/devices/system/node/node<N>/meminfo` per node per window, no root.
  They come after `top3`, so `lib.sh`'s readers of fields 1 and 4 are unchanged; a host without
  NUMA records none, and a relaunch onto a file an older sampler began keeps that file's
  layout. "The over-limit re-run" says how to read a spill from them.
- **`max_rss_mb` is MiB (2026-12-20, KERMI-6).** A probe row's and measure.py's `max_rss_mb` is
  `ru_maxrss` / 1024, and Linux gives `ru_maxrss` in KiB. probe.py's row schema now says so
  (`probe.rss_mib`), and so do select_queries.py's exclusion notes (`rss ... MiB`). The key keeps
  its name so that existing rows and their readers still work. `over_limit.py` and
  `check_scale.py` already printed GiB.

## Expected cost

These estimates predate dropping cardinality (2026-11-18), which removes the shared cells'
second optimiser pass from the prescreen and the timed plan, so they are now high.

R-MAT adds to every stage. On the dev host its shared cells' single runs over the grid sum to
about 34 min per optimiser and the binary hash join's to about 25 min plus three timeouts;
with DuckDB, Nemo, the levels arm and the `materialize` guards, its prescreen is several
hours there, so expect 6-12 h of R-MAT prescreen on the node. Its timed plan is small (at
most three Criterion queries per benchmark, short by the 10 s rule). The scale-24 candidates
cost about 10-40 min each to generate (uniform, mild) and up to an hour per probe; Graph500's
generation alone is about 13 h on the dev host.

On the dev host the prepared sweep's prescreen was estimated at about 2.9 h. Broadwell's
cores are slower (expect 1.5–2×), so about 4–6 h. The timed pilot plan is about a tenth of
the sweep's (one replicate instead of three, at most three queries per set, 10 samples):
roughly 3–5 h with the engine phase. The scale phase depends on what the candidates cost,
which is what it measures: H2O 1e8 and SNAP `com-youtube` in under an hour each, WatDiv 1000
a couple of hours (an hour of preprocessing, then the probes; its incoming-star templates
time out at 300 s each), H2O 1e9 several hours. So 12–24 h before H2O 1e9, which is last.
The pilot now measures each tier's cost (`logs/review-<part>.out`).

## Validation (dev host, 2026-11-10)

In a scratch copy (`../pilot-validate-2026-11-10/`, hard links, the prepared sweep's
`bin/kermit-d8e9d9d`), through loom's job queue, with small stand-ins: LUBM, Oxford uniform
s1, SNAP Amazon and JOB template 1 for the main plan; H2O 1e7 under the 1e8 name (and the
thread curve at N = 1, 4, 16); SNAP Amazon under the YouTube name; `watdiv.10M` with the
stress-1000 queries under the WatDiv 1000 name; probe timeout 60–120 s; no H2O 1e9.

- **Run 1 (job 3080, 3 h 12 min, exit 0):** prescreen, trim, plan (101 steps, est. 1.2 h),
  review (DEADLINE 0) and every timed step passed: 0 timeouts, 0 kills, timed steps 0.78x
  their estimates. Two bugs, both fixed in both dirs:
  - `run_bench.sh` set `SAMPLES` (the Criterion count), clobbering `lib.sh`'s `SAMPLES` (the
    host-samples file). `contention_during` then waited its 75 s timeout after every step
    (about 2 h of the run) and recorded no contention. Renamed `CRIT_SAMPLES`.
  - `gen_scale.sh` and `scale_probe.sh` were not executable: every scale stage failed rc 126
    (`soft` recorded each and the chain went on). `chmod +x`.
- **Run 2 (job 3210, 22 min, exit 0):** the 6 sanity steps re-ran with the fix (the contention
  value is recorded again; ~25 s per step remains, the wait for the next 30 s host sample),
  then every pilot stage: generation and probes of all three stand-ins, all verified, and
  WatDiv's 492 cell counts equal DuckDB's; the thread plan (12 steps) ran with `serial`,
  `socket` and `all` placements as designed.
- Not exercised here: numactl itself (this host has one NUMA node, so pin.sh used taskset),
  `systemd-run`, the real 1e8/1e9/YouTube/watdiv.100M sizes, and `build.sh` on the node.

### Re-validation with R-MAT (dev host, 2026-11-12)

After R-MAT went in and `COMMIT` moved to `b912016f`: a fresh scratch copy
(`../pilot-validate-rmat-2026-11-12/`, marker `VALIDATION`), the `b912016f` binary built with
both engines, stand-ins as above plus R-MAT `rmat-uniform-s12` and `rmat-graph500-s12` for the
grid (R-MAT watchdog 120 s instead of 900 s) and scale-12 graphs under the three
`rmat24u/m/g` names (`RMAT24_ROWS` 2·16·2¹²). H2O 1e7 and SNAP Amazon were regenerated by the
new binary.

- **Job 4682, 3 h 15 min, exit 0, no harness change needed.** Prescreen, trim, plan (145
  steps, est. 1.9 h), review and every timed step passed: 0 timeouts, 0 kills. Every report
  and probe row at schema v8 (808).
- R-MAT selection followed the harness's own rule: `rmat-uniform-s12` 3 Criterion queries
  per optimiser (the pilot cap; `clique4` trimmed), `rmat-graph500-s12` `triangle` in
  Criterion and `clique4` (16–49 s per cell) in the side set. Under the 120 s stand-in
  watchdog HashTrie timed out on Graph500 `path3` and `cycle4` (cost-based) and TreeTrie on
  `path3` (cardinality), so those were excluded there; the real 900 s watchdog is what keeps
  them. DuckDB timed out on Graph500 `clique4` (7.9 GB) and Nemo was excluded on two
  queries by the `materialize` limit, both engine-only.
- Plan short names (`ru12`, `rg12`, `rg12s`), the `keys` arm on R-MAT, the side runs
  (`side/probe.jsonl`) and `analyse.py`'s R-MAT tables (by scale per skew, column/tree per
  skew) all came out as designed.
- Scale phase: the three `rmat24*` stand-ins generated and their scan probe verified on all
  five cells (counts equal DuckDB's), as did H2O, SNAP and WatDiv.
- R-MAT prescreen took 38 min for the two s12 points (2.5 min uniform, 36 min Graph500, most of
  it in watchdog waits), on a busy host (other cores up to 16 busy). That is in line with the
  ladder-based estimate under Expected cost, which stands.

### Validation of the paper unit (dev host, 2026-11-17/18)

After the paper unit went in (item 6): a scratch copy (`../pilot-validate-paper-2026-11-17/`,
marker `VALIDATION`) of the R-MAT validation copy's binary (`b912016f`), staged benchmarks
and prescreen (570 rows), with the new scripts restricted to the same stand-in workloads
(LUBM, SNAP Amazon, JOB 1, Oxford uniform s1, `rmat-uniform-s12`, `rmat-graph500-s12`).

- **Prescreen (job 7932, 16 min, exit 0, status 0).** The real `prescreen.sh` skipped every
  recorded probe and ran only the new guards: 59 rows, all verified against `expected`
  (`paper8` 39 on all six benchmarks, `paper8-le` and `paper8-le-sp` 10 each on R-MAT), so
  the full stack at presized:8 answers every query right. No timeout, kill or
  `PRESCREEN_BAD`.
- **Selection and plan.** `select_queries.py` kept every new guard (no missing query, every
  estimate under `ARM_MAX_MIN`). Against the old scripts' plan (145 steps) the new one has
  155: the 10 new units (`pp8` ×6, the ablation ×4), and `lz` changed only by its added
  `end-to-end`. Every other step was identical by content. The estimate rose 17 %; a
  `pp8` step is estimated at 1.2–2.5× a `keys` step on the same benchmark (lazy expansion's
  fresh build per `iteration` sample, plus `end-to-end`).
- **Timed (job 7933, 9 steps, `RUN_EXIT=0`).** The default and `e2e` units, `lz` and `pp8` on
  LUBM, and `pp8`, `pp8-le` and `pp8-le-sp` on `rmat-graph500-s12`: every step `END rc=0`,
  every report verified, `end_to_end` present exactly on the units in `sweep.E2E_GUARDS`,
  placement `both` for presized:8. `analyse.py` printed the `end_to_end` table against the
  `e2e` unit and the ablation table against `pp8`. The `awk: … host-samples.tsv` lines in its
  log are the contention check missing the sampler, which only `chain.sh` starts.
- **After `cardinality` was dropped (2026-11-18, the other session's edit):** the combined
  scripts plan 131 steps on the same data, all cost-based, with the same 10 paper units and
  `lz`'s `end-to-end`; the current `analyse.py` prints the same tables.
- The numbers are dev-host single runs and 10-sample Criterion medians on a busy host, one
  query per R-MAT benchmark: calibration, not results. Exact space is the exception: on
  R-MAT and SNAP the paper unit's indexes are about 1.8× the default's (the tuple-count
  sizing), on JOB 1 about 0.6×.

### Validation of the tiers (dev host, 2026-11-18)

In a scratch copy (`../pilot-validate-tiers-2026-11-18/`, marker `VALIDATION`), the binary
of 6359b05a built there, stand-ins per tier (R-MAT uniform and Graph500 s12, JOB 1, H2O 1e7;
LUBM, SNAP Amazon; Oxford uniform s1, LSQB SF 0.1), H2O 1e7 and SNAP Amazon as the scale
candidates, probe watchdog 120 s, the quiet gate off (`BUSY_MAX=64`).
- Dry runs before it (Tasks 7-9 of kermit's plan; the final review rebuilt the old plan
  without trims): on the 2026-11-18 validation copy's prescreen rows, every step of the old
  plan is in exactly one tier's part, by content, with and without `PILOT`; nothing else was
  added but K-sweep steps (`compare_plans.py`).
- The build (job 8469, 2.5 min) ended `BUILD_EXIT=0`; its first attempt (job 8464) exited 1
  after 2 s with an empty log, and an unchanged retry succeeded, so the cause is unknown.
  Tier 1's prescreen and selection (job 8482, 36 min) wrote `queries-t1.json` and a K sweep of
  two natural entries (H2O q5, JOB 1 1c); no entry had to be forced.
- The chain (job 8545, 4 h 45 min, exit 0, no `FAILED`) ran `PRESCREEN_REUSED tier 1`,
  `TIER_DONE 1 cut=0`, `PRESCREEN tier 2`, `SCALE h2o1e8`, `THREADS`, `TIER_DONE 2 cut=0`,
  `PRESCREEN tier 3`, `SCALE snapyt`, `TIER_DONE 3 cut=0` and `CHAIN_EXIT=0`: 102 steps in
  `plan-t1.tsv`, 41 in `plan-t2.tsv`, 0 in `plan-t2r3.tsv` (replicate 1 only) and 53 in
  `plan-t3.tsv`, plus 9 thread-curve steps, 205 step logs, every one ending `END rc=0`. Its
  first launch (job 8526) was cancelled after step 1, because the gate's contention test
  (`CONTENDED_MAX`, a 2.5-core mark over the last 120 s, which `BUSY_MAX` does not turn off)
  held step 2 for 15 min on a host busy with other sessions' builds. The chain was relaunched
  with `CONTENDED_MAX=1000` (the one environment change; no script was edited) and resumed
  from step 2, so no step was contended or skipped.
- `analyse.py` printed the four tier lines (each all done, none skipped or failed), the
  K-sweep table (K* from the prescreen: H2O q5 index/hash 5.74, JOB 1 1c index/tree 80.5,
  index/column 34.8, index/hash 156) and the LSQB headings; a K step's report carried
  `queries_per_build` equal to its K; `check_scale.py` found 0 disagreements against DuckDB.
- On a second copy: a `HOLD-t2` expired after `HOLD_TIER_MAX_S=60` and every prescreen was
  reused, every step skipped as done and both scale stages `SCALE_REUSED`; with one tier-1
  step un-finished and a 30 s budget, `DEADLINE_SKIP` named it, then `TIER_DONE 1 cut=1`,
  `TIER_CUT 2: an earlier tier was cut by the deadline` and `CHAIN_EXIT=0` followed, and no
  tier-2 step ran; without `PILOT` and `DEADLINE` the chain exited 1 with `FAILED no
  DEADLINE` before anything ran. 154 of the harness's tests passed.
- Not exercised: WatDiv under `cardinality` (WatDiv is not a stand-in; its probes differ from
  the others only by the output file), numactl, `systemd-run`, the real scales.

### Validation of the DuckDB re-run (dev host, 2026-12-20)

In a scratch copy under the thesis run dir (`kermi18-work/validate/`, marker `VALIDATION`),
through loom's job queue, with the quiet gate off (`BUSY_MAX=64`, `CONTENDED_MAX=1000`).
- **The binary:** kermit 3576fcb8 from the archive in `<run>-duckdb/src`, `cargo build
  --release --locked` with both engines (job 34442, 2 min). The sweep's `Cargo.lock` was
  accepted unchanged, and the binary links the libduckdb 1.4.4 store path the sweep's binary
  links. `scripts/build.sh` itself was not run: it calls `nix develop`.
- **The stand-in for the thesis run dir:** the sweep's own plan rows, query sets and benchmark
  YAMLs for LUBM, Oxford uniform s1 and zipf s4, JOB 1 and JOB 20, with the dev host's copies of
  their data, and H2O 1e7 under the scale candidate name `sw-h2o-1e8-pre`.
- **The smoke** (job 34443, 31 s): `SMOKE_EXIT=0`. 15 probe rows verified at v9, each with a
  planning value; the two Criterion runs gave `end_to_end` and `planning` for every query.
- **The run** (job 34444, 27 min, `CHAIN_EXIT=0`): `duckdb_rerun.py plan` gave 35 steps (25
  `engines`, 10 `side-engines`), every one `END rc=0`, none killed, timed out or skipped. The
  timed steps took 16.6 min against 28.9 estimated from the node's prescreen. All 25 side rows
  and the scale stand-in's 20 rows are verified at v9 with a planning value; the six
  candidates that were not staged printed `SCALE_SKIP`; `check_scale.py` compared 12 counts
  with DuckDB's and none disagreed.
- **`analyse.py`** on the thesis run with `DUCKDB_RUN` set to the copy printed the header
  (35 of 35 steps, 135 reports and probe rows, none off v9), a table for LUBM, JOB and Oxford
  and the side rows. Without a re-run its output on the thesis run is the final one
  (`kermi3-work/final-analyse-ol.out`) plus the seven caveat lines.
- Not exercised: numactl (one NUMA node, so `pin.sh` used taskset), `build.sh` on the node, a
  deadline cut, and the real scale candidates.
