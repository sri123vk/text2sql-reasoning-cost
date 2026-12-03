#!/usr/bin/env python3
"""Scope 3 runner: N agents working on the same database at the same time.

Two workload shapes:
  users     (default) N agents share one queue of a database's questions, so N
            different questions on that database are in flight at once
            (many users of one database).
  attempts  every question is answered by K concurrent attempts (best-of-K);
            use --temperature > 0 so the attempts differ.

Memory conditions:
  none      no memory
  private   each agent keeps its own fact memory (scope 2, per agent)
  shared    one fact board per database, written and read by all agents (scope 3)

Board knobs (shared and private): --placement prefix|question, --publish
question|epoch:K|immediate, --verify on|off. See rr/shared_board.py.

Databases run one at a time by default (--parallel-dbs 1), so the measured
concurrency is exactly N agents on one database.

Writes trajectories.jsonl (scorable with scripts/score.py), board_log.jsonl,
metrics.jsonl (vLLM /metrics samples) and run_summary.json.

Example:
  python scripts/run_concurrent.py --tasks bird/subset.json --db-dir bird/duckdb \
      --dbs codebase_community,card_games,formula_1 --agents 8 --memory shared \
      --placement prefix --publish question --verify on --use-evidence --out runs_s3/shared_n8
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.request
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from rr.agent import Agent  # noqa: E402
from rr.db import db_path, open_backend  # noqa: E402
from rr.llm import OpenAICompatLLM  # noqa: E402
from rr.mechanisms import build_mechanisms  # noqa: E402
from rr.shared_board import SharedBoard  # noqa: E402
from rr.tools import ToolEnv  # noqa: E402
from run_agent import git_dirty, git_rev, lib_versions  # noqa: E402

METRIC_KEYS = ("prefix_cache", "kv_cache", "gpu_cache", "cache_usage", "num_requests",
               "prompt_tokens", "generation_tokens", "num_preemptions")


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True)
    p.add_argument("--db-dir", required=True)
    p.add_argument("--engine", default="duckdb", choices=["duckdb", "sqlite"])
    p.add_argument("--out", required=True)
    p.add_argument("--dbs", default=None, help="comma list of db_ids (default: all in the task file)")
    p.add_argument("--split", default="all", choices=["all", "heldout", "design"])
    p.add_argument("--limit-per-db", type=int, default=None)
    p.add_argument("--workload", default="users", choices=["users", "attempts"])
    p.add_argument("--agents", type=int, default=4, help="concurrent agents per database (users) "
                   "or attempts per question (attempts)")
    p.add_argument("--parallel-dbs", type=int, default=1)
    p.add_argument("--memory", default="shared", choices=["none", "private", "shared"])
    p.add_argument("--placement", default="prefix", choices=["prefix", "question"])
    p.add_argument("--publish", default="question", help="question | epoch:K | immediate")
    p.add_argument("--verify", default="on", choices=["on", "off", "strict"],
                   help="strict = on, and join facts must be key joins (v5 check)")
    p.add_argument("--inject-false", type=int, default=0,
                   help="shared board: propose this many false facts per database before agents start")
    p.add_argument("--extra-mechanisms", default="none",
                   help="non-memory mechanisms applied to every agent, e.g. short_thoughts+loop_stop")
    p.add_argument("--llm", default="openai", choices=["openai", "mock"])
    p.add_argument("--base-url", default="http://localhost:8000/v1")
    p.add_argument("--model", default="Qwen/Qwen2.5-Coder-7B-Instruct")
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--max-tokens", type=int, default=768)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--max-steps", type=int, default=15)
    p.add_argument("--use-evidence", action="store_true")
    p.add_argument("--max-rows", type=int, default=20)
    p.add_argument("--db-threads", type=int, default=None)
    p.add_argument("--metrics-interval", type=float, default=5.0)
    # knobs shared with run_agent.py / build_mechanisms
    p.add_argument("--memory-budget-chars", type=int, default=1500)
    p.add_argument("--memory-prefix-budget-chars", type=int, default=4000)
    p.add_argument("--memory-kinds", default="tables,schema,values,join,failure")
    p.add_argument("--singleflight-ttl", type=float, default=30.0,
                   help="singleflight_memo: seconds a finished tool result is served to other agents")
    p.add_argument("--mask-keep-last", type=int, default=2)
    p.add_argument("--mask-trigger-chars", type=int, default=6000)
    p.add_argument("--memory-mode", default="online")
    p.add_argument("--memory-load-dir", default=None)
    return p.parse_args(argv)


class MetricsSampler(threading.Thread):
    """Polls vLLM's Prometheus endpoint and keeps the cache / queue series."""

    def __init__(self, base_url, path, interval):
        super().__init__(daemon=True)
        self.url = re.sub(r"/v1/?$", "", base_url.rstrip("/")) + "/metrics"
        self.path, self.interval = path, interval
        self.stop = threading.Event()
        self.ok = None

    def sample(self, tag="tick"):
        try:
            with urllib.request.urlopen(self.url, timeout=5) as r:
                text = r.read().decode("utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - no metrics (mock LLM, other server): just skip
            self.ok = False
            return
        vals = {}
        for ln in text.splitlines():
            if ln.startswith("#") or not any(k in ln for k in METRIC_KEYS):
                continue
            name, _, v = ln.rpartition(" ")
            try:
                vals[name] = float(v)
            except ValueError:
                pass
        self.ok = True
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps({"t": round(time.time(), 3), "tag": tag, "m": vals}) + "\n")

    def run(self):
        while not self.stop.wait(self.interval):
            self.sample()


def make_llm(args, tasks, seed):
    if args.llm == "mock":
        from rr.mock import MockLLM
        return MockLLM({t["question"].strip(): t for t in tasks}, seed=seed)
    return OpenAICompatLLM(args.base_url, args.model, temperature=args.temperature,
                           max_tokens=args.max_tokens, seed=seed)


def main(argv=None):
    args = parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    if os.path.exists(os.path.join(args.out, "trajectories.jsonl")):
        sys.exit(f"{args.out} already has trajectories; use a new --out (no resume: concurrent "
                 "board runs are not resumable without changing what agents saw)")
    with open(args.tasks, encoding="utf-8") as f:
        tasks = json.load(f)
    for t in tasks:
        t.setdefault("gold_sql", t.get("SQL"))
        if not args.use_evidence:
            t["evidence"] = ""
    if args.split != "all":
        tasks = [t for t in tasks if t.get("split") == args.split]
    by_db = OrderedDict()
    for t in tasks:
        by_db.setdefault(t["db_id"], []).append(t)
    if args.dbs:
        want = [d.strip() for d in args.dbs.split(",") if d.strip()]
        missing = [d for d in want if d not in by_db]
        if missing:
            sys.exit(f"databases not in task file: {missing}")
        by_db = OrderedDict((d, by_db[d]) for d in want)
    if args.limit_per_db:
        by_db = OrderedDict((d, ts[: args.limit_per_db]) for d, ts in by_db.items())
    n_tasks = sum(len(v) for v in by_db.values())

    config = vars(args) | {"git_rev": git_rev(), "git_dirty": git_dirty(), "versions": lib_versions(),
                           "started": time.strftime("%Y-%m-%d %H:%M:%S"), "n_tasks": n_tasks,
                           "dbs_run": list(by_db)}
    with open(os.path.join(args.out, "config.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(config, f, indent=2)

    board_log = os.path.join(args.out, "board_log.jsonl")
    verify = args.verify in ("on", "strict")
    budget = args.memory_prefix_budget_chars if args.placement == "prefix" else args.memory_budget_chars
    kinds = tuple(args.memory_kinds.split(","))
    boards = []

    def new_board(owner):
        b = SharedBoard(os.path.join(args.out, "memory", owner), board_log, publish=args.publish,
                        verify=verify, owner=owner, budget_chars=budget, kinds=kinds,
                        strict_joins=(args.verify == "strict"),
                        placement=args.placement)
        boards.append(b)
        return b

    shared = new_board("shared") if args.memory == "shared" else None
    extra = build_mechanisms(args.extra_mechanisms, args.out, args)

    traj_path = os.path.join(args.out, "trajectories.jsonl")
    write_lock = threading.Lock()
    counter = {"n": 0, "errors": 0}
    per_db_wall = {}

    def write(rec):
        with write_lock:
            with open(traj_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, default=str) + "\n")
            counter["n"] += 1
            print(f"[{counter['n']}] {rec['db_id']} q{rec['question_id']} agent{rec['agent_id']} "
                  f"att{rec['attempt']} {rec['status']} steps={len(rec['steps'])}", file=sys.stderr)

    def open_shared_backend(db_id):
        """DuckDB: one backend per database, shared by its agents. A second connect() to the
        same file in this process reuses the locked instance and cannot apply the backend's
        safety settings, so per-agent connections fail. Each query already runs on its own
        cursor; the catalog is read once here so agents never touch the base connection."""
        be = open_backend(args.engine, db_path(args.engine, args.db_dir, db_id), threads=args.db_threads)
        for t in be.tables():
            be.columns(t)
        return be

    def make_agent(db_id, i, seed, shared_backend=None):
        # SQLite connections are not thread-safe, so SQLite agents each open their own
        backend = shared_backend or open_backend(args.engine, db_path(args.engine, args.db_dir, db_id),
                                                 threads=args.db_threads)
        mem = []
        if args.memory == "shared":
            mem = [shared]
        elif args.memory == "private":
            mem = [new_board(f"{db_id}_agent{i}")]
        # memory last, so its block sits at the end of the system prompt (append-only prefix)
        return Agent(make_llm(args, tasks, seed), ToolEnv(backend, max_rows=args.max_rows), extra + mem,
                     max_steps=args.max_steps, use_evidence=args.use_evidence)

    def run_one(agent, i, task, pos, attempt):
        for m in agent.mechs:
            if isinstance(m, SharedBoard):
                m._tl.agent = i
        t_begin = time.time()
        try:
            rec = agent.run(task)
        except Exception as e:  # noqa: BLE001
            with write_lock:
                counter["errors"] += 1
                with open(os.path.join(args.out, "errors.jsonl"), "a", encoding="utf-8") as f:
                    f.write(json.dumps({"question_id": task["question_id"], "db_id": task["db_id"],
                                        "agent_id": i, "error": repr(e),
                                        "traceback": traceback.format_exc()}) + "\n")
            print(f"HARNESS ERROR {task['db_id']} q{task['question_id']} agent{i}: {e!r}", file=sys.stderr)
            return
        rec.update(started_at=round(t_begin, 3), finished_at=round(time.time(), 3),
                   agent_id=i, attempt=attempt, order_in_db=pos, workload=args.workload,
                   memory=args.memory, n_agents=args.agents,
                   mechanisms=f"{args.extra_mechanisms}|{args.memory}:{args.placement}:{args.publish}:verify-{args.verify}")
        write(rec)

    def run_db(db_id, db_tasks):
        t0 = time.perf_counter()
        shared_be = open_shared_backend(db_id) if args.engine == "duckdb" else None
        agents = [make_agent(db_id, i, args.seed + i, shared_be) for i in range(args.agents)]
        if args.inject_false and shared is not None:
            from rr.shared_board import inject_false
            res = inject_false(shared, db_id, shared_be or agents[0].tools.db, args.inject_false, args.seed)
            with write_lock:
                with open(os.path.join(args.out, "injected.jsonl"), "a", encoding="utf-8") as f:
                    for r in res:
                        f.write(json.dumps(dict(r, db_id=db_id)) + "\n")
        if args.workload == "users":
            q = deque(enumerate(db_tasks))
            qlock = threading.Lock()

            def worker(i):
                while True:
                    with qlock:
                        if not q:
                            return
                        pos, task = q.popleft()
                    run_one(agents[i], i, task, pos, 0)

            with ThreadPoolExecutor(max_workers=args.agents) as ex:
                for fu in [ex.submit(worker, i) for i in range(args.agents)]:
                    fu.result()
        else:
            with ThreadPoolExecutor(max_workers=args.agents) as ex:
                for pos, task in enumerate(db_tasks):
                    futs = [ex.submit(run_one, agents[i], i, dict(task), pos, i) for i in range(args.agents)]
                    for fu in futs:
                        fu.result()
        per_db_wall[db_id] = round(time.perf_counter() - t0, 3)

    sampler = MetricsSampler(args.base_url, os.path.join(args.out, "metrics.jsonl"), args.metrics_interval)
    if args.llm != "mock":
        sampler.sample("start")
        sampler.start()
    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.parallel_dbs) as ex:
        for fu in [ex.submit(run_db, d, ts) for d, ts in by_db.items()]:
            fu.result()
    wall = time.perf_counter() - t_start
    if args.llm != "mock":
        sampler.stop.set()
        sampler.sample("end")
    for b in boards:
        b.flush()
    stats = {}
    for b in boards:
        for key, d in b.stats.items():
            for kind, v in d.items():
                stats.setdefault(key, {}).setdefault(kind, 0)
                stats[key][kind] += v
    summary = {"wall_s": round(wall, 3), "per_db_wall_s": per_db_wall, "records": counter["n"],
               "harness_errors": counter["errors"], "board_stats": stats,
               "metrics_available": sampler.ok}
    with open(os.path.join(args.out, "run_summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps(summary, indent=2), file=sys.stderr)
    if counter["errors"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
