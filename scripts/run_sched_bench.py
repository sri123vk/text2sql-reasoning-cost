#!/usr/bin/env python3
"""Idea 4 benchmark: N agents over many databases at once, with a client-side scheduler
(rr/sched) deciding the admission order of their LLM requests.

Compared to scripts/run_concurrent.py:
  - one pool of --agents workers serves all databases (--driver steal), instead of N agents
    per database behind a per-database barrier (--driver barrier reproduces that);
  - every LLM call goes through rr.sched.Dispatcher with --policy
      fcfs | vllm_priority | las | aff_las | aff_las_len   (docs/design/scheduler.md);
  - per-request and per-question timestamps are logged.

Outputs in --out:
  trajectories.jsonl  same records as run_concurrent.py (score with scripts/score.py)
  requests.jsonl      one line per LLM call: arrival/admit/done times, queue, role, prefix,
                      predicted vs actual tokens, cached tokens, priority sent, window
  questions.jsonl     one line per question: arrival/start/end, latency, calls, queue time
  metrics.jsonl       vLLM /metrics snapshots (running, waiting, KV usage, prefix hits, TTFT)
  gpu.csv             nvidia-smi utilization (if present)
  run_summary.json    makespan, throughput, latency percentiles, worker idle time
Analysis: scripts/analysis/sched_report.py.

vLLM: --policy vllm_priority needs the server started with --scheduling-policy priority.
The client-holding policies use an AIMD window on vLLM congestion by default (--window auto).

Laptop dry run (no GPU): --llm fake (MockLLM text + rr.sched.fake.FakeEngine timing):
  python scripts/run_sched_bench.py --tasks <tasks.json> --db-dir <duckdb dir> --llm fake \
      --agents 16 --policy aff_las_len --out runs_sched/dry_aff
"""
import argparse
import json
import os
import statistics
import sys
import threading
import time
import traceback
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from rr.agent import Agent  # noqa: E402
from rr.db import db_path, open_backend  # noqa: E402
from rr.llm import OpenAICompatLLM  # noqa: E402
from rr.mechanisms import build_mechanisms  # noqa: E402
from rr.sched import Dispatcher, ScheduledLLM, make_policy  # noqa: E402
from rr.sched.driver import QuestionPool  # noqa: E402
from rr.sched.metrics import GPUSampler, MetricsPoller  # noqa: E402
from rr.shared_board import SharedBoard  # noqa: E402
from rr.tools import ToolEnv  # noqa: E402


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True)
    p.add_argument("--db-dir", required=True)
    p.add_argument("--engine", default="duckdb", choices=["duckdb", "sqlite"])
    p.add_argument("--out", required=True)
    p.add_argument("--dbs", default=None)
    p.add_argument("--split", default="all", choices=["all", "heldout", "design"])
    p.add_argument("--limit-per-db", type=int, default=None)
    p.add_argument("--repeat", type=int, default=1,
                   help="serve each question this many times (more load from the same set; "
                        "repeats get question_id suffix '#k' in questions.jsonl only)")
    # load / driver
    p.add_argument("--agents", type=int, default=16, help="total concurrent agent workers")
    p.add_argument("--driver", default="steal", choices=["steal", "barrier"])
    p.add_argument("--max-agents-per-db", type=int, default=None)
    p.add_argument("--arrival-rate", type=float, default=0.0,
                   help="open loop: questions per minute (Poisson); 0 = closed loop")
    p.add_argument("--slo-s", type=float, default=None, help="question deadline = arrival + this")
    # scheduler
    p.add_argument("--policy", default="fcfs", choices=["fcfs", "vllm_priority", "las", "aff_las", "aff_las_len"])
    p.add_argument("--window", default="auto",
                   help="max in-flight requests for client-holding policies: an int, 'auto' "
                        "(AIMD on vLLM congestion starting at --agents), or 'none'")
    p.add_argument("--kv-budget-tokens", type=int, default=None)
    p.add_argument("--prefix-capacity-tokens", type=int, default=None,
                   help="LRU model of the prefix cache for warmth (default: unlimited, TTL only)")
    p.add_argument("--prefix-ttl-s", type=float, default=60.0)
    p.add_argument("--group-delay-s", type=float, default=2.0)
    p.add_argument("--max-wait-s", type=float, default=60.0)
    p.add_argument("--las-quantum", type=float, default=64.0,
                   help="attained-service level i starts at quantum*(2^i - 1) service tokens")
    p.add_argument("--kv-hi", type=float, default=0.90)
    p.add_argument("--kv-lo", type=float, default=0.70)
    # LLM
    p.add_argument("--llm", default="openai", choices=["openai", "mock", "fake"])
    p.add_argument("--base-url", default="http://localhost:8000/v1")
    p.add_argument("--model", default="Qwen/Qwen2.5-Coder-7B-Instruct")
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--max-tokens", type=int, default=768)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--fake-kv-tokens", type=int, default=60_000)
    p.add_argument("--fake-max-seqs", type=int, default=256)
    p.add_argument("--fake-time-scale", type=float, default=0.2)
    p.add_argument("--fake-out-scale", type=float, default=3.0)
    p.add_argument("--fake-server-policy", default=None, choices=[None, "fcfs", "priority"],
                   help="default: priority for --policy vllm_priority, else fcfs")
    # agent
    p.add_argument("--max-steps", type=int, default=15)
    p.add_argument("--use-evidence", action="store_true")
    p.add_argument("--max-rows", type=int, default=20)
    p.add_argument("--db-threads", type=int, default=None)
    p.add_argument("--memory", default="shared", choices=["none", "private", "shared"])
    p.add_argument("--placement", default="prefix", choices=["prefix", "question"])
    p.add_argument("--publish", default="question")
    p.add_argument("--verify", default="on", choices=["on", "off", "strict"])
    p.add_argument("--extra-mechanisms", default="none")
    p.add_argument("--metrics-interval", type=float, default=1.0)
    # knobs read by build_mechanisms (same defaults as run_concurrent.py)
    p.add_argument("--memory-budget-chars", type=int, default=1500)
    p.add_argument("--memory-prefix-budget-chars", type=int, default=4000)
    p.add_argument("--memory-kinds", default="tables,schema,values,join,failure")
    p.add_argument("--singleflight-ttl", type=float, default=30.0)
    p.add_argument("--mask-keep-last", type=int, default=2)
    p.add_argument("--mask-trigger-chars", type=int, default=6000)
    p.add_argument("--memory-mode", default="online")
    p.add_argument("--memory-load-dir", default=None)
    p.add_argument("--memory-echo-chars", type=int, default=0)
    p.add_argument("--memory-no-verify-joins", action="store_true")
    p.add_argument("--memory-no-rich", action="store_true")
    p.add_argument("--ugt-tau-run", type=float, default=0.95)
    p.add_argument("--ugt-tau-explore", type=float, default=0.8)
    p.add_argument("--ugt-tau-submit", type=float, default=0.9)
    p.add_argument("--ugt-taus-file", default=None, help="JSON from scripts/calibrate_ugt.py")
    p.add_argument("--learned-stop-model", default="results/analysis/learned_stop/model.json")
    p.add_argument("--learned-stop-value", type=float, default=None)
    a = p.parse_args(argv)
    if a.ugt_taus_file:
        with open(a.ugt_taus_file, encoding="utf-8") as f:
            taus = json.load(f)
        a.ugt_tau_run, a.ugt_tau_explore, a.ugt_tau_submit = taus["tau_run"], taus["tau_explore"], taus["tau_submit"]
    return a


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 3)


def load_tasks(args):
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
    if args.repeat > 1:
        by_db = OrderedDict((d, [dict(t, _rep=k) for k in range(args.repeat) for t in ts]) for d, ts in by_db.items())
    return tasks, by_db


def main(argv=None):
    args = parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    if os.path.exists(os.path.join(args.out, "trajectories.jsonl")):
        sys.exit(f"{args.out} already has trajectories; use a new --out")
    tasks, by_db = load_tasks(args)
    n_tasks = sum(len(v) for v in by_db.values())
    with open(os.path.join(args.out, "config.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(vars(args) | {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "n_tasks": n_tasks,
                                "dbs_run": list(by_db)}, f, indent=2)

    # -- LLM backend and metrics ------------------------------------------------------
    engine = None
    if args.llm == "fake":
        from rr.sched.fake import FakeEngine
        sp = args.fake_server_policy or ("priority" if args.policy == "vllm_priority" else "fcfs")
        engine = FakeEngine(max_num_seqs=args.fake_max_seqs, kv_capacity_tokens=args.fake_kv_tokens,
                            policy=sp, time_scale=args.fake_time_scale)
    poller = None
    if args.llm != "mock":
        poller = MetricsPoller(args.base_url, os.path.join(args.out, "metrics.jsonl"), args.metrics_interval,
                               fetch=engine.metrics_text if engine else None)
    gpu = GPUSampler(os.path.join(args.out, "gpu.csv")) if args.llm == "openai" else None

    policy = make_policy(args.policy, las_quantum=args.las_quantum, group_delay_s=args.group_delay_s,
                         max_wait_s=args.max_wait_s)
    win, adaptive = None, False
    if policy.client_hold:
        if args.window == "auto":
            win, adaptive = args.agents, poller is not None
        elif args.window != "none":
            win = int(args.window)
    disp = Dispatcher(policy, window=win, kv_budget_tokens=args.kv_budget_tokens, adaptive=adaptive,
                      poller=poller, prefix_capacity_tokens=args.prefix_capacity_tokens,
                      prefix_ttl_s=args.prefix_ttl_s, kv_hi=args.kv_hi, kv_lo=args.kv_lo,
                      max_window=max(args.agents, 8), log_path=os.path.join(args.out, "requests.jsonl"))

    def make_inner(seed):
        if args.llm in ("mock", "fake"):
            from rr.mock import MockLLM
            m = MockLLM({t["question"].strip(): t for t in tasks}, seed=seed)
            if args.llm == "mock":
                return m
            from rr.sched.fake import FakeEngineLLM
            return FakeEngineLLM(engine, m, out_scale=args.fake_out_scale)
        return OpenAICompatLLM(args.base_url, args.model, temperature=args.temperature,
                               max_tokens=args.max_tokens, seed=seed)

    # -- memory, backends, agents (lazily per worker x database) ------------------------
    board_log = os.path.join(args.out, "board_log.jsonl")
    budget = args.memory_prefix_budget_chars if args.placement == "prefix" else args.memory_budget_chars
    kinds = tuple(args.memory_kinds.split(","))
    boards = []

    def new_board(owner):
        b = SharedBoard(os.path.join(args.out, "memory", owner), board_log, publish=args.publish,
                        verify=args.verify in ("on", "strict"), owner=owner, budget_chars=budget, kinds=kinds,
                        strict_joins=(args.verify == "strict"), placement=args.placement)
        boards.append(b)
        return b

    shared = new_board("shared") if args.memory == "shared" else None
    version_fn = (lambda db: shared._version.get(db, 0)) if shared else None
    extra = build_mechanisms(args.extra_mechanisms, args.out, args)
    be_lock = threading.Lock()
    backends = {}

    def backend_for(db_id):
        if args.engine != "duckdb":
            return open_backend(args.engine, db_path(args.engine, args.db_dir, db_id), threads=args.db_threads)
        with be_lock:
            if db_id not in backends:
                be = open_backend(args.engine, db_path(args.engine, args.db_dir, db_id), threads=args.db_threads)
                for t in be.tables():
                    be.columns(t)
                backends[db_id] = be
            return backends[db_id]

    llms = [ScheduledLLM(make_inner(args.seed + i), disp, worker=i, version_fn=version_fn)
            for i in range(args.agents)]
    agents = {}

    def agent_for(i, db_id):
        if (i, db_id) not in agents:
            mem = [shared] if shared else ([new_board(f"{db_id}_agent{i}")] if args.memory == "private" else [])
            agents[(i, db_id)] = Agent(llms[i], ToolEnv(backend_for(db_id), max_rows=args.max_rows), extra + mem,
                                       max_steps=args.max_steps, use_evidence=args.use_evidence)
        return agents[(i, db_id)]

    # -- run ------------------------------------------------------------------------------
    pool = QuestionPool(by_db, mode=args.driver, max_per_db=args.max_agents_per_db,
                        arrival_rate_per_min=args.arrival_rate, seed=args.seed)
    t0 = pool.t0
    wlock = threading.Lock()
    counter = {"n": 0, "errors": 0}
    paths = {k: os.path.join(args.out, f"{k}.jsonl") for k in ("trajectories", "questions", "errors")}

    def append(kind, rec):
        with open(paths[kind], "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, default=str) + "\n")

    def worker(i):
        cur = None
        while True:
            got = pool.next(cur)
            if got is None:
                if cur is not None:
                    pool.leave(cur)
                return
            db_id, task, t_arr = got
            cur = db_id
            rep = task.get("_rep", 0)
            task = {k: v for k, v in task.items() if k != "_rep"}
            qkey = f"{task['question_id']}#{rep}" if args.repeat > 1 else str(task["question_id"])
            ag = agent_for(i, db_id)
            for m in ag.mechs:
                if isinstance(m, SharedBoard):
                    m._tl.agent = i
            deadline = (t_arr + args.slo_s) if args.slo_s else None
            llms[i].set_context(db_id, qkey, deadline)
            t_start = time.monotonic()
            rec, err = None, None
            try:
                rec = ag.run(task)
            except Exception as e:  # noqa: BLE001
                err = e
            t_end = time.monotonic()
            pool.done(db_id)
            disp.program_end(qkey)
            qs = llms[i].q_stats
            qrec = {"qid": qkey, "question_id": task["question_id"], "db_id": db_id, "worker": i,
                    "t_arrive": round(t_arr - t0, 4), "t_start": round(t_start - t0, 4),
                    "t_end": round(t_end - t0, 4), "latency_s": round(t_end - t_arr, 4),
                    "wait_worker_s": round(t_start - t_arr, 4), "calls": qs["calls"],
                    "queue_s": round(qs["queue_s"], 4), "llm_s": round(qs["llm_s"], 4),
                    "deadline_met": (t_end <= deadline) if deadline else None,
                    "status": rec["status"] if rec else "harness_error", "repeat": rep}
            with wlock:
                append("questions", qrec)
                if rec is None:
                    counter["errors"] += 1
                    append("errors", {"question_id": task["question_id"], "db_id": db_id, "agent_id": i,
                                      "error": repr(err), "traceback": "".join(traceback.format_exception(err))})
                    print(f"HARNESS ERROR {db_id} q{task['question_id']} agent{i}: {err!r}", file=sys.stderr)
                    continue
                if rep == 0:  # accuracy is scored once per question
                    rec.update(agent_id=i, attempt=0, workload="sched", memory=args.memory, n_agents=args.agents,
                               policy=args.policy, driver=args.driver,
                               mechanisms=f"{args.extra_mechanisms}|{args.memory}:{args.placement}:"
                                          f"{args.publish}:verify-{args.verify}")
                    append("trajectories", rec)
                counter["n"] += 1
                print(f"[{counter['n']}/{n_tasks}] {db_id} q{qkey} w{i} {rec['status']} "
                      f"lat={qrec['latency_s']:.1f}s queue={qrec['queue_s']:.1f}s", file=sys.stderr)

    if poller:
        poller.sample("start")
        poller.start()
    if gpu:
        gpu.start()
    disp.start()
    with ThreadPoolExecutor(max_workers=args.agents) as ex:
        for fu in [ex.submit(worker, i) for i in range(args.agents)]:
            fu.result()
    makespan = time.monotonic() - t0
    disp.stop()
    if poller:
        poller.stop()
        poller.sample("end")
    if gpu:
        gpu.stop()
    if engine:
        engine.close()
    for b in boards:
        b.flush()

    qrows = []
    if os.path.exists(paths["questions"]):
        with open(paths["questions"], encoding="utf-8") as f:
            qrows = [json.loads(x) for x in f if x.strip()]
    lat = [q["latency_s"] for q in qrows if q["status"] != "harness_error"]
    summary = {
        "policy": args.policy, "driver": args.driver, "agents": args.agents, "llm": args.llm,
        "questions": len(lat), "harness_errors": counter["errors"], "makespan_s": round(makespan, 3),
        "throughput_q_per_min": round(60 * len(lat) / makespan, 3) if makespan else None,
        "latency_p50_s": pct(lat, 0.50), "latency_p95_s": pct(lat, 0.95), "latency_p99_s": pct(lat, 0.99),
        "latency_mean_s": round(statistics.mean(lat), 3) if lat else None,
        "client_queue_mean_s_per_q": round(statistics.mean(q["queue_s"] for q in qrows), 3) if qrows else None,
        "worker_idle_s": round(pool.idle_s, 3), "dispatcher": disp.stats, "final_window": disp.window,
        "window_trace": disp.window_trace[-200:], "metrics_available": poller.ok if poller else None,
        "length_predictor": {k: round(v, 1) for k, v in disp.predictor.mean.items()},
    }
    if engine:
        summary["fake_engine"] = {k: round(v, 3) if isinstance(v, float) else v for k, v in engine.c.items()}
    with open(os.path.join(args.out, "run_summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=2)
    print(json.dumps({k: v for k, v in summary.items() if k != "window_trace"}, indent=2), file=sys.stderr)
    if counter["errors"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
