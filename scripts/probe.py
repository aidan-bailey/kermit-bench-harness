"""One probe of a benchmark: `kermit bench probe <bench>` for one (cell, optimiser, arm),
with every output line timestamped as it arrives. The prescreen and the side timing both
use it.

For each query, `bench probe` builds the query's indexes once (the describe step), times
that build, reads the exact space and counts the answer (also timed). It verifies the count
against `expected`, prints its metadata block, and pushes the query's report, rewriting
the report file atomically. So for each query:

    build_s     = the report's single-run `build` value
    count_s     = the report's single-run `iteration` value (the verified count); on an
                  engine that cannot stream (Nemo), its `materialize` value, how it counts
    materialize_s = the single-run `materialize` value (`--materialize` in the arm flags),
                  null when the query is over `--materialize-max-bytes` (materialize_note
                  then holds the report's `materialize: skipped: ...` line)
    planning_s  = the single-run `planning` value (report v9 on: a kermit cell's query from
                  text to plan, DuckDB preparing its statement); null from an older binary,
                  and on Nemo, which has no planning step of its own
    space_bytes = the report's exact `space` value
    max_rss_mb  = the invocation's peak RSS, `ru_maxrss` / 1024 (rss_mib): Linux gives
                  `ru_maxrss` in KiB, so the value is MiB despite the key's name (KERMI-6).
                  Labelled MB it is off by 4.9%, and divided by 1024 and labelled GB by 7.4%.
                  One per invocation, so every query of an invocation records the same peak.
                  The key keeps its name: probe.jsonl rows and their readers use it
    interval_s  = metadata header time - time of the last line before it
                = the previous query's drop and report write + this query's build and
                  count; for an invocation's first query (the benchmark's `calib`) it
                  also holds process start, load and planning

Watchdog: when no line arrives for --timeout seconds (one build and count ran that long;
default sweep.watchdog_s(bench), 900 s for R-MAT, sweep.QUERY_TIMEOUT_S otherwise),
the process is killed and the query in progress is recorded `timeout`. A process killed by
anything else (the chain's cgroup memory cap) records `killed`. The query in progress is
the first one missing from the report. The remaining queries then run one per invocation
(`-q`, `mode: single`), and their interval is taken as build + count, since each
invocation's single header also holds the load.

    python3 -I probe.py <kermit> <bench> <cell> <optimiser> <out.jsonl> --label L
        [--arm NAME] [--arm-flags "..."] [--timeout S] [--materialize-max-bytes N]

`--materialize-max-bytes` defaults to sweep.MATERIALIZE_MAX_BYTES; only the over-limit re-run
(over_limit.sh) passes another, and every row records the limit it ran under.

Appends one JSON object per query to out.jsonl. A rerun skips (label, bench, cell,
optimiser, arm, query) keys already recorded. Exit 3 if any query returned a wrong count or
failed (not a timeout or a kill): a correctness problem.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yaml  # noqa: E402

from sweep import (BENCH_DIR, CALIB, CELL_ARGS, MATERIALIZE_MAX_BYTES,  # noqa: E402
                   RUN, cell_args, watchdog_s)

HEADER = "--- bench probe metadata"
QUERY = re.compile(r"^\s+query:\s+(\S+)")


def report_values(report: Path) -> dict[str, dict]:
    """Per query, what the report states: single-run build and count, exact space, answer
    rows, plan, schema version, and whether it was verified. A missing report (the process died before its
    first push) states nothing."""
    try:
        reports = json.loads(report.read_text())
    except (OSError, ValueError):
        return {}
    out = {}
    for r in reports:
        v = {(e["function"], e["estimator"]): e["value"] / 1e9 for e in r["values"]
             if e["estimator"] == "single"}
        space = next((e["value"] for e in r["values"] if (e["function"], e["estimator"]) == ("space", "exact")), None)
        mat = v.get(("materialize", "single"))
        # A query over --materialize-max-bytes skips materialize (`materialize: skipped: ...`);
        # an engine that cannot stream (Nemo) then runs nothing and verifies nothing.
        note = next((m["value"] for m in r["metadata"]
                     if m["label"] == "materialize" and str(m["value"]).startswith("skipped")), None)
        out[r["axes"]["query"]] = {
            "build_s": v.get(("build", "single")),
            # The verified count: the streamed count, or, on an engine that cannot stream
            # (Nemo), the materialize run, which is how it counts.
            "count_s": v.get(("iteration", "single"), mat),
            "materialize_s": mat,
            "materialize_note": note,
            "planning_s": v.get(("planning", "single")),
            "space_bytes": space,
            "answer_rows": r["axes"].get("answer_rows"),
            "plan": r["axes"].get("plan"),
            "schema_version": r.get("schema_version"),
            "verified": bool(r["axes"].get("verified", False)),
        }
    return out


CHILD: list[subprocess.Popen] = []  # the running `bench probe`, for the signal handler


def on_signal(signum, _frame):
    """The child runs in its own session (so the watchdog can kill its whole group), out of
    reach of a SIGTERM sent to this probe's group (run_bench.sh's `timeout`, a stopped
    chain). Kill it too, or it would keep running into the next step. The signal often comes
    twice (`timeout` signals the whole group, and `uv run` forwards it again), so later ones
    are ignored while this one exits."""
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    for p in CHILD:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    raise SystemExit(128 + signum)


def rss_mib(ru) -> float:
    """A child's peak RSS in MiB, from its `resource.struct_rusage`: Linux's `ru_maxrss` is in
    KiB. Probe rows store it as `max_rss_mb`, a name that predates KERMI-6; the unit is MiB."""
    return round(ru.ru_maxrss / 1024, 1)


def invoke(kermit, bench, cell, opt, flags, only, timeout, report,
           mat_max=MATERIALIZE_MAX_BYTES):
    """Runs one `bench probe`; returns (per-query header records, exit info)."""
    report.unlink(missing_ok=True)
    cmd = [kermit, "bench", "--report-json", str(report), "probe", bench,
           *(["-q", only] if only else []), *cell_args(cell, flags), "--optimiser", opt,
           "--materialize-max-bytes", str(mat_max), *flags]
    env = dict(os.environ, KERMIT_WORKSPACE=str(RUN / "src"),
               XDG_CACHE_HOME=str(RUN / "cache"), RUST_BACKTRACE="0")
    t_start = time.monotonic()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                         start_new_session=True)
    CHILD[:] = [p]
    last = [time.monotonic()]
    timed_out = threading.Event()
    done = threading.Event()

    def watchdog():
        while not done.wait(1.0):
            if time.monotonic() - last[0] > timeout:
                timed_out.set()
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                return

    threading.Thread(target=watchdog, daemon=True).start()
    headers: list[dict] = []  # in order of their metadata blocks
    prev_line_t = t_start
    in_meta = False
    tail: list[str] = []
    buf = b""
    while True:
        chunk = os.read(p.stdout.fileno(), 1 << 16)
        if not chunk:
            break
        now = time.monotonic()
        buf += chunk
        *lines, buf = re.split(rb"[\r\n]", buf)
        for raw in lines:
            line = raw.decode(errors="replace")
            if not line.strip():
                continue
            tail = (tail + [line])[-12:]
            if line.startswith(HEADER):
                headers.append({"interval_s": round(now - prev_line_t, 4)})
                in_meta = True
            elif in_meta and (m := QUERY.match(line)):
                headers[-1]["query"] = m.group(1)
            elif not line.startswith(" "):
                in_meta = False
            prev_line_t = now
        last[0] = now
    _, status, ru = os.wait4(p.pid, 0)
    done.set()
    CHILD.clear()
    code = os.waitstatus_to_exitcode(status)
    text = "\n".join(tail)
    info = {"exit": code, "timed_out": timed_out.is_set(),
            "wall_s": round(time.monotonic() - t_start, 3),
            "max_rss_mb": rss_mib(ru),
            "wrong": "verification failed" in text, "panicked": "panicked" in text,
            "tail": text[-1500:] if code != 0 else ""}
    return headers, info


def bench_queries(bench: str) -> list[str]:
    d = yaml.safe_load((BENCH_DIR / bench / "benchmark.yml").read_text())
    return [q["name"] for q in d["queries"]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("kermit")
    ap.add_argument("bench")
    ap.add_argument("cell", choices=list(CELL_ARGS))
    ap.add_argument("optimiser")
    ap.add_argument("out", type=Path)
    ap.add_argument("--label", required=True)
    ap.add_argument("--arm", default="default")
    ap.add_argument("--arm-flags", default="")
    ap.add_argument("--timeout", type=float, default=None)  # None: sweep.watchdog_s(bench)
    ap.add_argument("--materialize-max-bytes", type=int, default=MATERIALIZE_MAX_BYTES)
    args = ap.parse_args()
    mat_max = args.materialize_max_bytes
    timeout = args.timeout if args.timeout is not None else watchdog_s(args.bench)
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    flags = shlex.split(args.arm_flags)
    key = (args.label, args.bench, args.cell, args.optimiser, args.arm)
    work = args.out.parent / "work" / "-".join(key)
    work.mkdir(parents=True, exist_ok=True)

    records = [json.loads(l) for l in args.out.read_text().splitlines()] if args.out.exists() else []
    done = {r["query"] for r in records
            if (r["label"], r["bench"], r["cell"], r["optimiser"], r["arm"]) == key}
    names = bench_queries(args.bench)
    todo = [q for q in names if q not in done]
    if not todo:
        return 0
    # A cell skips only the queries it has already recorded under its own key: one cell's
    # timeout says nothing about another structure's join on the same plan (the pilot,
    # 2026-12-10: ColumnTrie was fastest on queries TreeTrie timed out on). The rule that
    # skipped such queries (2026-10-25) is gone; such a cell now runs to its own watchdog.
    base = {"label": args.label, "bench": args.bench, "cell": args.cell,
            "optimiser": args.optimiser, "arm": args.arm, "flags": args.arm_flags,
            "materialize_max_bytes": mat_max}
    bad = 0

    def emit(rec):
        nonlocal bad
        rec = {**base, **rec}
        if rec["status"] in ("wrong", "fail"):
            bad += 1
        with args.out.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        print(json.dumps({k: rec.get(k) for k in ("query", "status", "interval_s", "build_s",
                                                  "count_s", "max_rss_mb")}), flush=True)

    def rounded(x):
        return None if x is None else round(x, 6)

    def record_ok(name, stated, interval, mode):
        return {"query": name, "status": "verified" if stated["verified"] else "unverified",
                "mode": mode, "interval_s": round(interval, 4),
                **{k: rounded(stated[k]) for k in ("build_s", "count_s", "materialize_s")},
                # Nine decimals: planning takes micro- to milliseconds.
                "planning_s": None if stated["planning_s"] is None else round(stated["planning_s"], 9),
                **{k: stated[k] for k in ("materialize_note", "space_bytes", "answer_rows", "plan",
                                          "schema_version")}}

    def failure(name, info, mode):
        # A SIGKILL the watchdog did not send is the chain's memory cap (the cgroup's OOM
        # kill). Any other end without the query's report is a failure: a panic, an error
        # exit, another signal, or a clean exit that skipped a query.
        status = ("timeout" if info["timed_out"] else "wrong" if info["wrong"]
                  else "killed" if info["exit"] == -signal.SIGKILL else "fail")
        return {"query": name, "status": status, "mode": mode, "exit": info["exit"],
                "max_rss_mb": info["max_rss_mb"], "tail": info["tail"]}

    # One invocation over the whole benchmark (its first query is `calib`).
    if len(todo) == len(names):
        report = work / "report.json"
        headers, info = invoke(args.kermit, args.bench, args.cell, args.optimiser, flags, None,
                               timeout, report, mat_max=mat_max)
        stated = report_values(report)
        interval = {h["query"]: h["interval_s"] for h in headers if "query" in h}
        finished = [n for n in names if n in stated and n in interval]
        for n in finished:
            emit({**record_ok(n, stated[n], interval[n], "bench"),
                  "max_rss_mb": info["max_rss_mb"], "invocation_wall_s": info["wall_s"]})
        if info["exit"] == 0 and len(finished) == len(names):
            return 3 if bad else 0
        current = next((n for n in names if n not in finished), None)
        if current is None:  # every query finished, yet the process failed (its report?)
            emit({**failure("_exit", info, "bench"), "status": "fail"})
            return 3
        emit(failure(current, info, "bench"))
        todo = [n for n in names if n not in finished and n != current]

    # The rest, one per invocation.
    for name in todo:
        if name == CALIB:
            continue
        report = work / f"report-{name}.json"
        _, info = invoke(args.kermit, args.bench, args.cell, args.optimiser, flags, name,
                         timeout, report, mat_max=mat_max)
        stated = report_values(report).get(name)
        if info["exit"] == 0 and stated:
            emit({**record_ok(name, stated, (stated["build_s"] or 0.0) + (stated["count_s"] or 0.0), "single"),
                  "max_rss_mb": info["max_rss_mb"], "invocation_wall_s": info["wall_s"]})
        else:
            emit(failure(name, info, "single"))
    return 3 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
