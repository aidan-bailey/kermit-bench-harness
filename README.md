# Pilot sweep, prepared 2026-11-10 (not launched)

The dress rehearsal for the thesis sweep, to run on the **benchmark node**: a dedicated
machine with 2 × quad-core Intel Xeon E5-2637 v4 @ 3.5 GHz (Broadwell-EP, 15 MB L3 per
socket), hyperthreading on (16 logical CPUs), 768 GiB of RAM (384 GiB per NUMA node), and
NixOS 25.05. Its wall-clock budget is not known yet.

**Status: prepared, NOT launched.** The harness is the prepared sweep's
(`../full-sweep-2026-10-27/`, see its README for the design), made portable and extended
(below). It was validated end to end on the dev host in a scratch copy (Validation, below).

## What the pilot is for (the user, 2026-11-10)

Two sweeps: this pilot, then the thesis sweep. The user's decisions:
1. **Commit:** b912016f, local master on 2026-11-12 (the user, 2026-11-12, moving it from
   d8e9d9d2, the prepared sweep's commit, so the pilot rehearses R-MAT; it also carries LSQB
   and the generated-benchmark kind layer, which the harness does not use). The code freeze
   comes after the pilot, so the thesis sweep runs a binary the pilot did not rehearse, and
   it gets a short smoke run at the frozen commit first.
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
   (`make_plan.py` `REPS`), with the `keys` arm, and since 2026-11-17 the paper unit and
   the paper's ablation (item 6).
4. **Reporting:** the pilot's probe results (verified single runs) may appear in the thesis
   as a **preliminary** appendix, labelled as pilot data. Its Criterion numbers (one
   replicate, 10 samples) are calibration only. `environment.txt` and every report path are
   under this run dir, and `environment.txt` opens with the PILOT marker.
6. **The paper unit (the user, 2026-11-17):** the closest-to-paper HashTrie configuration
   (Freitag et al., VLDB 2020, and TUM-I2082), which no arm ran before: every arm changes
   one knob from kermit's default, while the paper's own ablation starts from every
   optimisation on. `sweep.PAPER` (arm `pp8`, guard `paper8`):
   `--ds-layout-pruning on --ds-layout-expansion lazy --ds-layout-levels keys --ds-config
   root-capacity=tuples,child-capacity=tuples,load-factor=0.8 --ds-build
   hash-trie=presized:8`, SipHash kept (the paper names no hash function), so it differs
   from the default by the paper's optimisations alone.
   - It runs on the hash cell of every workload, cost-based, in every replicate its
     workload runs, and has a guard on every benchmark.
   - Its build runs on `sweep.PAPER_THREADS` = 8 threads (placement `both`), which the
     thesis sweep sets from this pilot's thread curve. Compare its `build` with `p8` and
     `ps8` only.
   - On R-MAT, the sweep's random graphs, the paper's ablation (`sweep.PAPER_ABLATION`, the
     shape of TUM-I2082's Table 6) adds `pp8-le` (lazy expansion off) and `pp8-le-sp`
     (pruning off as well). The table's last step, partitioning off, is left out: kermit
     has no unpartitioned parallel build, so it would also drop the threads.
   - `end-to-end` is measured on the units with lazy expansion (`lz`, `pp8`) and on the
     ablation's steps (`sweep.E2E_GUARDS`), since lazy expansion moves child building out
     of `build` into `iteration`. `analyse.py` compares them with the engine phase's `e2e`
     unit (the default Layouts), and the ablation's steps with `pp8`.

## What it runs

`scripts/chain.sh`, unattended, each stage resumable:
1. **Environment** (`environment.txt`): the commit, the binary, the CPU topology, NUMA,
   every placement's `numactl` line, frequency settings, NUMA balancing.
2. **Full prescreen** (`prescreen.sh`): every benchmark × the three shared cells under
   cost-based (`sweep.OPTS`; cardinality dropped 2026-11-18), then the index cell, DuckDB and Nemo, and the arm guards, all verified
   (`prescreen/probe.jsonl`). The appendix's rows come from here.
3. **Query sets** (`select_queries.py`): the sweep's rule, then the pilot trim (`PILOT`): at
   most three Criterion queries per set (cheapest, median and dearest by the rule's cost)
   and one side query (the cheapest); the rest go under `trimmed`.
4. **Plan** (`make_plan.py`): sanity, replicate 1 with every cell and arm, its side timing,
   and the engine phase. No replicates 2–3, no LUBM extras. Criterion 10 samples.
5. **Review** (`review.py`): the estimate. The pilot writes `DEADLINE` = 0 (no budget)
   unless one was written by hand: its job is to run everything once and measure it.
6. **Timed run** (`run_bench.sh`), every step placed by `pin.sh`.
7. **Scale-up and thread phases** (pilot only; a failure prints `SCALE_FAILED` and the chain
   goes on):
   - `gen_scale.sh h2o1e8` → `stage.py scale` → `scale_probe.sh sw-h2o-1e8`;
   - the **thread curve** (`make_plan.py threads` → `plan-threads.tsv` → `run_bench.sh`):
     TreeTrie `parallel:N`, HashTrie `parallel:N` and `presized:N` (root-capacity=tuples)
     at N = 1, 2, 4, 8, 16, beside TreeTrie and HashTrie serial and HashTrie
     root-capacity=tuples, `build space` on the H2O 1e8 query with the dearest HashTrie
     build;
   - `snapyt`, `wd1000`, `rmat24u`, `rmat24m`, then `h2o1e9` and finally `rmat24g`:
     generate, stage, probe (four kermit cells and DuckDB, cost-based, verified where the
     generator gives `expected`). The R-MAT scale-24 candidates are generated with
     `triangle` but probed on one scan query, `Q(X, Y) :- edge(X, Y)`, with its exact count
     (536,870,912 rows): it builds the one `edge` index the grid's queries build, so it
     measures build, space and peak RSS at scale 24 without hours of join (watchdog 3600 s);
   - `check_scale.py` (`logs/check_scale.out`): what each candidate cost to generate (wall
     time, peak RSS) and to probe, and WatDiv 1000's counts checked cell against DuckDB
     (it has no ground truth).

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
3. **Build** (about 5 min on 8 cores; needs flakes enabled):

       cd <dir>/pilot-2026-11-10 && scripts/build.sh > logs/build.log 2>&1

4. **Run:**

       nix shell nixpkgs#numactl nixpkgs#uv nixpkgs#python3 -c \
         setsid nohup systemd-run --user --scope -p MemoryMax=640G -p MemorySwapMax=0 \
           -p OOMPolicy=continue scripts/chain.sh >> logs/chain.log 2>&1 < /dev/null & disown

   `MemoryMax=640G` leaves the node 128 GiB. `OOMPolicy=continue` matters (chain.sh).
   The node needs network access for uv (pyyaml, the preprocessor's dependencies) and for
   SNAP's `com-youtube` download.
- **Progress:** `logs/chain.log` (stages; `CHAIN_EXIT=0` or `FAILED <stage>`;
  `SCALE_FAILED` lines), `logs/prescreen.out`, `logs/run_bench.out`,
  `logs/run_bench-threads.out`, `logs/gen_scale.out`, `logs/scale_probe.out`.
- **Watch:** `kill -0 $(cat logs/chain.pid)`. **Stop:** kill that PID and its children;
  relaunching resumes.
- **Budget:** write a unix time to `DEADLINE` to impose one; the guard rereads it.
- **Bring back:** everything but `sources/`, `cache/` and `target-build/`, for
  `analyse.py` and `check_scale.py` on the dev host.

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
  COMMIT (b912016f) predates it, so the index cell still runs the derived order until COMMIT
  moves. Backup of the scripts before the edit: `../pilot-backups/`.

- **Portable:** every source dataset is in `sources/` (`sources/README.md`); `sweep.py` and
  `stage.py` read nothing outside the run dir (Oxford's copies are checked against their
  recorded digests; their `~/.cache` originals stay on the dev host); `build.sh` reads no
  repository (`src/` ships as the archive of COMMIT, b912016f since 2026-11-12) and builds with 8 jobs;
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
  `prescreen.sh` probes its guards after the `keys` guards (`paper_guards`), `select_queries.py`
  estimates them with `end-to-end` and lazy's fresh build per sample, `make_plan.py` adds the
  units, and `analyse.py` prints the `end_to_end` and ablation tables. The `lz` arm's
  estimate and its new `end-to-end` follow the same sets, so the old `lz` steps change too.

## Expected cost

These estimates predate dropping cardinality (2026-11-18), which removes the shared cells'
second optimiser pass from the prescreen and the timed plan, so they are now high.

R-MAT adds to every stage. On the dev host its shared cells' single runs over the grid sum to
about 34 min per optimiser and the binary hash join's to about 25 min plus three timeouts;
with DuckDB, Nemo, the `keys` arm and the `materialize` guards, its prescreen is several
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
