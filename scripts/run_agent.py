#!/usr/bin/env python3
"""Run the instrumented agent over a task file and write one JSON line per task.

Questions on the same database run in their given order (required for
cross-question memory); different databases run in parallel workers.

Example (vLLM serving Qwen2.5-Coder-7B-Instruct on localhost:8000):
  python scripts/run_agent.py --tasks data/subset.json --db-dir data/duckdb \
      --model Qwen/Qwen2.5-Coder-7B-Instruct --mechanisms none --out runs/baseline
"""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import traceback
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rr.agent import Agent  # noqa: E402
from rr.db import db_path, open_backend  # noqa: E402
from rr.llm import OpenAICompatLLM  # noqa: E402
from rr.mechanisms import build_mechanisms  # noqa: E402
from rr.normalize import result_key  # noqa: E402
from rr.tools import ToolEnv  # noqa: E402


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True, help="JSON list of tasks (make_subset.py output)")
    p.add_argument("--db-dir", required=True)
    p.add_argument("--engine", default="duckdb", choices=["duckdb", "sqlite"])
    p.add_argument("--out", required=True)
    p.add_argument("--llm", default="openai", choices=["openai", "mock"])
    p.add_argument("--base-url", default="http://localhost:8000/v1")
    p.add_argument("--model", default="Qwen/Qwen2.5-Coder-7B-Instruct")
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--max-tokens", type=int, default=768)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--max-steps", type=int, default=15)
    p.add_argument("--use-evidence", action="store_true", help="give BIRD's evidence hint")
    p.add_argument("--mechanisms", default="none",
                   help="comma list: mask_obs, error_hints, dedup_actions, db_memory, db_memory_prefix, schema_upfront")
    p.add_argument("--workers", type=int, default=4, help="databases processed in parallel")
    p.add_argument("--order-seed", type=int, default=None,
                   help="shuffle question order within each database (memory order studies)")
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--db-threads", type=int, default=None)
    p.add_argument("--max-rows", type=int, default=20)
    # mechanism knobs
    p.add_argument("--mask-keep-last", type=int, default=2)
    p.add_argument("--mask-trigger-chars", type=int, default=6000)
    p.add_argument("--memory-budget-chars", type=int, default=1500)
    p.add_argument("--memory-prefix-budget-chars", type=int, default=4000,
                   help="db_memory_prefix: size of the shared system-prompt block")
    p.add_argument("--memory-mode", default="online", choices=["online", "frozen"])
    p.add_argument("--memory-load-dir", default=None)
    p.add_argument("--memory-kinds", default="tables,schema,values,join,failure")
    p.add_argument("--branch-k", type=int, default=4, help="candidates per branched step")
    p.add_argument("--controller-model", default="results/analysis/controller/model.json")
    p.add_argument("--controller-lambda", type=float, default=None)
    p.add_argument("--controller-mu", type=float, default=0.0)
    p.add_argument("--controller-scale", type=float, default=1.0)
    p.add_argument("--controller-stale-rate", type=float, default=0.0)
    p.add_argument("--controller-catalog-dir", default="results/analysis/warehouse/cache")
    p.add_argument("--controller-arms", default=None)
    p.add_argument("--controller-no-retrieve", action="store_true")
    p.add_argument("--controller-no-verify", action="store_true")
    p.add_argument("--controller-maintenance-usd", type=float, default=0.0)
    p.add_argument("--graph-budget-chars", type=int, default=3000)
    p.add_argument("--graph-kinds", default="join,loc,interp",
                   help="reasoning_graph: block kinds (join,loc,interp,schema)")
    p.add_argument("--graph-max-paths", type=int, default=2,
                   help="reasoning_graph: candidate paths shown (0 = block only)")
    p.add_argument("--graph-max-hops", type=int, default=3)
    p.add_argument("--graph-no-probe", action="store_true")
    p.add_argument("--graph-policy", default=None, choices=["none", "flush", "invalidate", "refresh"],
                   help="reasoning_graph maintenance policy (default: --maintain-policy)")
    p.add_argument("--graph-no-interp", action="store_true")
    p.add_argument("--graph-load-dir", default=None)
    p.add_argument("--spec-max-inject", type=int, default=4)
    p.add_argument("--spec-tau", type=float, default=0.6)
    p.add_argument("--spec-dup-memory", action="store_true")
    p.add_argument("--think-budget", type=int, default=512)
    p.add_argument("--think-budget-mode", default="auto", choices=["auto", "server", "client"])
    p.add_argument("--think-gate-budget", action="store_true",
                   help="cap thinking steps of ugt_think/think_mem_gate at --think-budget")
    p.add_argument("--think-gate-no-execute", action="store_true")
    p.add_argument("--think-ugt-no-commit", action="store_true")
    p.add_argument("--think-keep-reasoning-chars", type=int, default=4000)
    p.add_argument("--llm-stop-mode", default="server", choices=["server", "client"])
    p.add_argument("--mock-reasoning", action="store_true")
    p.add_argument("--record-llm", action="store_true", help="write every LLM call to <out>/llm_calls.jsonl")
    p.add_argument("--replay-llm", default=None, help="serve LLM calls from this llm_calls.jsonl (no server)")
    p.add_argument("--learned-stop-model", default="results/analysis/learned_stop/model.json")
    p.add_argument("--learned-stop-value", type=float, default=None,
                   help="learned_stop: LLM seconds one correct answer is worth (default: the model's)")
    p.add_argument("--interp-min-n", type=int, default=3)
    p.add_argument("--interp-tau-publish", type=float, default=0.5)
    p.add_argument("--interp-tau-retract", type=float, default=0.3)
    p.add_argument("--interp-z", type=float, default=1.645)
    p.add_argument("--interp-budget-chars", type=int, default=1500)
    p.add_argument("--interp-retract-mode", default="tombstone", choices=["tombstone", "drop"])
    p.add_argument("--interp-no-literals", action="store_true")
    p.add_argument("--interp-llm-extract", action="store_true")
    p.add_argument("--interp-load-dir", default=None)
    p.add_argument("--reflect-budget-chars", type=int, default=1500)
    p.add_argument("--rb-top-k", type=int, default=1)
    p.add_argument("--rb-scope", default="db", choices=["db", "global"])
    p.add_argument("--singleflight-ttl", type=float, default=30.0,
                   help="singleflight_memo: seconds a finished tool result is served to other agents")
    p.add_argument("--ugt-tau-run", type=float, default=0.95)
    p.add_argument("--ugt-tau-explore", type=float, default=0.8)
    p.add_argument("--ugt-tau-submit", type=float, default=0.9)
    p.add_argument("--ugt-taus-file", default=None,
                   help="JSON from scripts/calibrate_ugt.py; overrides the three --ugt-tau-* values")
    p.add_argument("--memory-echo-chars", type=int, default=0, help="db_memory_v5: echo budget (chars)")
    p.add_argument("--memory-no-verify-joins", action="store_true")
    p.add_argument("--memory-no-rich", action="store_true")
    p.add_argument("--split", default=None, help="run only 'design' or 'heldout' questions")
    # evolving-database runs (maintained_memory)
    p.add_argument("--maintain-policy", default="refresh", choices=["none", "flush", "invalidate", "refresh"])
    p.add_argument("--memory-layout", default="append", choices=["append", "grouped"])
    p.add_argument("--maintain-granularity", default="column", choices=["column", "table"])
    p.add_argument("--maintain-delta", action="store_true",
                   help="maintained_memory_v5: delta-level keys (a pure delete spares value facts whose listed values all remain)")
    p.add_argument("--change-stream", default=None,
                   help="JSON list of database changes applied between questions "
                        "(see rr/maintained_memory.py); each database is then run on a fresh "
                        "writable copy and every answer is scored when it is given")
    return p.parse_args(argv)


def load_changes(path):
    """{db_id: {question_id: [change, ...]}}: changes applied just before that question."""
    with open(path, encoding="utf-8") as f:
        changes = json.load(f)
    out = {}
    for ch in changes:
        out.setdefault(ch["db_id"], {}).setdefault(int(ch["before_qid"]), []).append(ch)
    return out


def score_now(backend, gold_sql, pred_sql, timeout=120):
    """Execution accuracy against the database as it is now (same rule as score.py
    without parity keys: set equality, then a 6-significant-digit float tolerance)."""
    g = backend.execute(gold_sql, timeout_s=timeout)
    if g.error:
        return {"correct": False, "correct_strict": False, "gold_error": g.error, "pred_error": None}
    gk = result_key(g.rows)[0]
    if not pred_sql:
        return {"correct": False, "correct_strict": False, "gold_error": None, "pred_error": None}
    x = backend.execute(pred_sql, timeout_s=timeout)
    if x.error:
        return {"correct": False, "correct_strict": False, "gold_error": None, "pred_error": x.error}
    strict = result_key(x.rows)[0] == gk
    loose = strict or (bool(x.rows) and result_key(x.rows, float_sig=6)[0] == result_key(g.rows, float_sig=6)[0])
    return {"correct": loose, "correct_strict": strict, "gold_error": None, "pred_error": None}


def git_rev():
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"],
                                       cwd=os.path.dirname(__file__), stderr=subprocess.DEVNULL).decode().strip()
    except Exception:  # noqa: BLE001
        # a `git archive` copy has no .git; pack.sh / the VM launcher write REVISION instead
        p = os.path.join(os.path.dirname(__file__), "..", "REVISION")
        return open(p, encoding="utf-8").read().strip() if os.path.exists(p) else None


def git_dirty():
    """True when the working tree has uncommitted changes (results may not match git_rev)."""
    try:
        return bool(subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"],
                                            cwd=os.path.dirname(__file__), stderr=subprocess.DEVNULL).strip())
    except Exception:  # noqa: BLE001
        return None


def lib_versions():
    out = {"python": sys.version.split()[0]}
    try:
        import duckdb
        out["duckdb"] = duckdb.__version__
    except ImportError:
        pass
    return out


def main(argv=None):
    args = parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    with open(args.tasks, encoding="utf-8") as f:
        tasks = json.load(f)
    for t in tasks:
        t.setdefault("gold_sql", t.get("SQL"))
        if not args.use_evidence:
            t["evidence"] = ""  # so no mechanism (e.g. db_memory retrieval) can read it
    if args.ugt_taus_file:
        with open(args.ugt_taus_file, encoding="utf-8") as f:
            taus = json.load(f)
        args.ugt_tau_run = taus["tau_run"]
        args.ugt_tau_explore = taus["tau_explore"]
        args.ugt_tau_submit = taus["tau_submit"]
    if args.split:
        tasks = [t for t in tasks if t.get("split") == args.split]
    if args.limit:
        tasks = tasks[: args.limit]

    traj_path = os.path.join(args.out, "trajectories.jsonl")
    done = set()
    if os.path.exists(traj_path):
        # keep complete records only: drop a half-written last line and old llm_error records
        # (those are retried), and rewrite the file if anything was dropped
        with open(traj_path, encoding="utf-8") as f:
            lines = [ln for ln in f if ln.strip()]
        keep = []
        for ln in lines:
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if not str(rec.get("status", "")).startswith("llm_error"):
                keep.append(ln if ln.endswith("\n") else ln + "\n")
                done.add(rec["question_id"])
        if len(keep) != len(lines):
            print(f"resume: dropped {len(lines) - len(keep)} incomplete/llm_error records", file=sys.stderr)
            with open(traj_path, "w", encoding="utf-8", newline="\n") as f:
                f.writelines(keep)
    changes = load_changes(args.change_stream) if args.change_stream else {}
    if done and args.change_stream:
        # the database copies have been changed by the earlier part of the run
        sys.exit(f"refusing to resume {args.out}: evolving-database runs must start from scratch")
    if done and "memory" in args.mechanisms and args.memory_mode == "online":
        print(f"resuming with {len(done)} done; memory store on disk is reused", file=sys.stderr)

    config = vars(args) | {"git_rev": git_rev(), "git_dirty": git_dirty(), "versions": lib_versions(),
                           "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                           "n_tasks": len(tasks)}
    cfg_path = os.path.join(args.out, "config.json")
    if done and os.path.exists(cfg_path):
        # never resume a run made with other code or settings: that would mix results
        with open(cfg_path, encoding="utf-8") as f:
            old = json.load(f)
        for k in ("git_rev", "mechanisms", "use_evidence", "model", "tasks", "max_steps", "seed",
                  "temperature", "memory_mode", "memory_budget_chars", "memory_prefix_budget_chars",
                  "maintain_policy", "memory_layout", "change_stream", "maintain_granularity",
                  "maintain_delta", "max_tokens", "think_budget", "llm_stop_mode"):
            if old.get(k) != config.get(k):
                sys.exit(f"refusing to resume {args.out}: {k} was {old.get(k)!r}, now {config.get(k)!r}")
        config["started"] = old["started"]
    with open(cfg_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(config, f, indent=2)
    with open(os.path.join(args.out, "config_history.jsonl"), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(config | {"invoked": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")

    by_db = OrderedDict()
    for t in tasks:
        by_db.setdefault(t["db_id"], []).append(t)
    if args.order_seed is not None:
        rng = random.Random(args.order_seed)
        for v in by_db.values():
            rng.shuffle(v)

    if args.llm == "mock":
        from rr.mock import MockLLM
        llm = MockLLM({t["question"].strip(): t for t in tasks}, seed=args.seed,
                      **({"reasoning": True} if args.mock_reasoning else {}))
    else:
        llm = OpenAICompatLLM(args.base_url, args.model, temperature=args.temperature,
                              max_tokens=args.max_tokens, seed=args.seed, stop_mode=args.llm_stop_mode)
    from rr.replay import wrap as wrap_llm  # --record-llm / --replay-llm (exact replay needs --db-threads 1)
    llm = wrap_llm(llm, args, args.out)
    mechs = build_mechanisms(args.mechanisms, args.out, args)
    write_lock = threading.Lock()
    counter = {"n": len(done), "errors": 0, "in_a_row": 0}
    err_path = os.path.join(args.out, "errors.jsonl")
    abort = threading.Event()

    def run_db(db_id, db_tasks):
        src = db_path(args.engine, args.db_dir, db_id)
        db_changes = changes.get(db_id, {})
        if args.change_stream:
            # a fresh copy per run: the original database file is never written
            work = os.path.join(args.out, "dbs", os.path.basename(src))
            os.makedirs(os.path.dirname(work), exist_ok=True)
            shutil.copyfile(src, work)
            backend = open_backend(args.engine, work, threads=args.db_threads, writable=True)
        else:
            backend = open_backend(args.engine, src, threads=args.db_threads)
        db_version, gold_override = 0, {}
        agent = Agent(llm, ToolEnv(backend, max_rows=args.max_rows), mechs,
                      max_steps=args.max_steps, use_evidence=args.use_evidence)
        for pos, task in enumerate(db_tasks):
            if abort.is_set():
                return
            if task["question_id"] in done:
                continue
            applied = []
            for ch in db_changes.get(int(task["question_id"]), []):
                sqls = ch["sql"] if isinstance(ch["sql"], list) else [ch["sql"]]
                for q in sqls:
                    backend.apply_change(q)
                db_version += 1
                gold_override.update({int(k): v for k, v in ch.get("gold_overrides", {}).items()})
                for m in mechs:
                    m.on_change(db_id, ch, backend)
                applied.append(ch.get("id"))
            try:
                rec = agent.run(task)
            except Exception as e:  # noqa: BLE001 - log and go on; not written, so a resume retries it
                with write_lock:
                    with open(err_path, "a", encoding="utf-8", newline="\n") as f:
                        f.write(json.dumps({"question_id": task["question_id"], "db_id": db_id,
                                            "order_in_db": pos, "error": repr(e),
                                            "traceback": traceback.format_exc()}) + "\n")
                    counter["errors"] += 1
                    counter["in_a_row"] += 1
                    if counter["in_a_row"] >= 5:  # e.g. the LLM server died: stop, don't burn the queue
                        abort.set()
                print(f"HARNESS ERROR {db_id} q{task['question_id']}: {e!r}", file=sys.stderr)
                if "memory" in args.mechanisms or args.change_stream:
                    abort.set()  # online memory depends on question order: don't skip ahead
                continue
            with write_lock:
                counter["in_a_row"] = 0
            rec["order_in_db"] = pos
            rec["mechanisms"] = args.mechanisms
            if args.change_stream:
                gold_now = gold_override.get(int(task["question_id"]), task.get("gold_sql_target") or rec["gold_sql"])
                rec.update(db_version=db_version, changes_applied=applied, gold_sql_now=gold_now,
                           online_score=score_now(backend, gold_now, rec["pred_sql"]))
            with write_lock:
                with open(traj_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(rec, default=str) + "\n")
                counter["n"] += 1
                print(f"[{counter['n']}/{len(tasks)}] {db_id} q{task['question_id']} "
                      f"{rec['status']} steps={len(rec['steps'])}", file=sys.stderr)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(run_db, d, ts) for d, ts in by_db.items()]
        for fu in futs:
            fu.result()
    print(f"wrote {traj_path}", file=sys.stderr)
    if abort.is_set():
        print("ABORTED after harness errors; rerun the same command to resume", file=sys.stderr)
    if counter["errors"]:
        print(f"WARNING: {counter['errors']} questions failed with harness errors, see {err_path}; "
              "rerun the same command to retry them", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
