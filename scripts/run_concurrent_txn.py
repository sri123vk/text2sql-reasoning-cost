#!/usr/bin/env python3
"""Concurrent agents on a database that changes DURING reasoning (transactional reasoning
memory, rr/txn_memory.py; design in docs/design/txn_memory.md).

N agents share each database's question queue (the 'users' workload of run_concurrent.py).
A change-applier thread per database applies the change stream to a private writable copy
while the agents run and publishes each change as a new database version.

  --memory none         no memory
           board        the current shared board (rr/shared_board.py): one version, no invalidation
           maintained   maintained_memory_v5 shared by the agents, maintained when a change is
                        announced (after the commit) and read at question start only
           txn          TxnMemory: MVCC fact versions, CDC maintenance inside the commit,
                        verification at the agent's snapshot, publication with begin = snapshot
  --isolation snapshot | read_committed   (agent reads: pinned per question attempt, or the newest
                        version per statement = a live database; the unversioned baselines use
                        read_committed)
  --submit-at snapshot | head             (where the final SQL runs; head = OCC validation)
  --stale-policy ignore | restart | reverify, --stale-scope injected | used, --validate keys | oracle
  --snapshot-mode copy | txn              (immutable version files, or DuckDB transactions)

Per record (trajectories.jsonl): txn.snapshot / exec_version / head_at_submit, consumed facts,
stale reads at the execution version (oracle: re-run each fact's check there), invariant
violation flags, restarts, LLM seconds including aborted attempts, and online_score: the answer
scored against the version its final SQL executed at (gold rewritten for that version).
run_summary.json aggregates them. txn_log.jsonl has changes, CDC maintenance, publications and
validations; metrics.jsonl has vLLM /metrics samples (prefix-cache hit rate, as in
run_concurrent.py). Score with run_summary.json / online_score, NOT scripts/score.py (which uses
the static gold of version 0).

Example (mock LLM, no GPU):
  python scripts/run_concurrent_txn.py --tasks toy/tasks.json --db-dir toy/duckdb --llm mock \
      --agents 4 --memory txn --change-stream toy/changes.json --out runs_txn/toy
"""
import argparse
import json
import os
import sys
import threading
import time
import traceback
from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from rr.agent import Agent  # noqa: E402
from rr.db import db_path  # noqa: E402
from rr.llm import OpenAICompatLLM  # noqa: E402
from rr.mechanisms import build_mechanisms  # noqa: E402
from rr.txn_memory import (Oracle, RecordingBoard, RecordingMaintained, RestartQuestion,  # noqa: E402
                           SnapshotBackend, TxnMemory, TxnSession, VersionCoordinator, consumed_for, exec_version, lineage)
from rr.tools import ToolEnv  # noqa: E402
from run_agent import git_dirty, git_rev, lib_versions, score_now  # noqa: E402
from run_concurrent import MetricsSampler  # noqa: E402


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True)
    p.add_argument("--db-dir", required=True)
    p.add_argument("--engine", default="duckdb", choices=["duckdb"])
    p.add_argument("--out", required=True)
    p.add_argument("--dbs", default=None)
    p.add_argument("--split", default="all", choices=["all", "heldout", "design"])
    p.add_argument("--limit-per-db", type=int, default=None)
    p.add_argument("--agents", type=int, default=8)
    p.add_argument("--parallel-dbs", type=int, default=1)
    p.add_argument("--memory", default="txn", choices=["none", "board", "maintained", "txn"])
    p.add_argument("--isolation", default=None, choices=["snapshot", "read_committed"],
                   help="default: snapshot for txn, read_committed for the other memories")
    p.add_argument("--submit-at", default="snapshot", choices=["snapshot", "head"])
    p.add_argument("--stale-policy", default="ignore", choices=["ignore", "restart", "reverify"])
    p.add_argument("--stale-scope", default="injected", choices=["injected", "used"])
    p.add_argument("--validate", default=None, choices=["keys", "oracle"],
                   help="stale detection at submit: CDC version ends (txn only) or re-running checks")
    p.add_argument("--max-restarts", type=int, default=2)
    p.add_argument("--snapshot-mode", default="copy", choices=["copy", "txn"])
    p.add_argument("--keep-snapshots", action="store_true")
    p.add_argument("--maintain-policy", default="refresh", choices=["none", "flush", "invalidate", "refresh"])
    p.add_argument("--memory-layout", default="append", choices=["append", "grouped"])
    p.add_argument("--maintain-granularity", default="column", choices=["column", "table"])
    p.add_argument("--extend-back", action="store_true", help="txn: publish with begin = earliest version "
                   "since which no change touched the fact's keys (default begin = snapshot)")
    p.add_argument("--verify", default="on", choices=["on", "off", "strict"], help="board / txn admission check")
    p.add_argument("--inject-false", type=int, default=0)
    p.add_argument("--change-stream", default=None)
    p.add_argument("--change-trigger", default="progress",
                   help="progress (apply change when trigger_pos questions have started) | period:SECONDS")
    p.add_argument("--change-delay-s", type=float, default=0.0,
                   help="progress trigger: wait this long after the trigger (lands mid-reasoning)")
    p.add_argument("--extra-mechanisms", default="none")
    p.add_argument("--llm", default="openai", choices=["openai", "mock"])
    p.add_argument("--mock-delay-s", type=float, default=0.0, help="mock LLM: sleep per call (concurrency tests)")
    p.add_argument("--base-url", default="http://localhost:8000/v1")
    p.add_argument("--model", default="Qwen/Qwen2.5-Coder-7B-Instruct")
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--max-tokens", type=int, default=768)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--max-steps", type=int, default=15)
    p.add_argument("--use-evidence", action="store_true")
    p.add_argument("--no-evidence", action="store_true",
                   help="overrides --use-evidence (run_scope3.sh always passes it): BIRD hints quote "
                        "literal values ('female refers to gender = F') that a recode makes wrong")
    p.add_argument("--max-rows", type=int, default=20)
    p.add_argument("--db-threads", type=int, default=None)
    p.add_argument("--metrics-interval", type=float, default=5.0)
    p.add_argument("--memory-prefix-budget-chars", type=int, default=4000)
    p.add_argument("--memory-budget-chars", type=int, default=1500)
    p.add_argument("--memory-kinds", default="tables,schema,values,join,failure")
    p.add_argument("--memory-mode", default="online")
    p.add_argument("--memory-load-dir", default=None)
    p.add_argument("--mask-keep-last", type=int, default=2)
    p.add_argument("--mask-trigger-chars", type=int, default=6000)
    p.add_argument("--singleflight-ttl", type=float, default=30.0)
    a = p.parse_args(argv)
    if a.no_evidence:
        a.use_evidence = False
    if a.isolation is None:
        a.isolation = "snapshot" if a.memory == "txn" else "read_committed"
    if a.validate is None:
        a.validate = "keys" if a.memory == "txn" else "oracle"
    if a.validate == "keys" and a.memory != "txn":
        p.error("--validate keys needs --memory txn (version ends come from its CDC)")
    if a.snapshot_mode == "txn" and a.isolation != "snapshot":
        p.error("--snapshot-mode txn supports --isolation snapshot only")
    return a


class _DelayLLM:
    def __init__(self, llm, delay):
        self.llm, self.delay = llm, delay

    def __getattr__(self, k):
        return getattr(self.llm, k)

    def chat(self, *a, **kw):
        time.sleep(self.delay)
        return self.llm.chat(*a, **kw)


def load_changes(path):
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        out = {}
        for ch in json.load(f):
            out.setdefault(ch["db_id"], []).append(ch)
    return out


def main(argv=None):
    args = parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    if os.path.exists(os.path.join(args.out, "trajectories.jsonl")):
        sys.exit(f"{args.out} already has trajectories; use a new --out (concurrent runs are not resumable)")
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
    changes = load_changes(args.change_stream)
    n_tasks = sum(len(v) for v in by_db.values())
    config = vars(args) | {"git_rev": git_rev(), "git_dirty": git_dirty(), "versions": lib_versions(),
                           "started": time.strftime("%Y-%m-%d %H:%M:%S"), "n_tasks": n_tasks, "dbs_run": list(by_db)}
    with open(os.path.join(args.out, "config.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(config, f, indent=2)

    txn_log = os.path.join(args.out, "txn_log.jsonl")
    log_lock = threading.Lock()
    budget = args.memory_prefix_budget_chars
    kinds = tuple(args.memory_kinds.split(","))
    mem_dir = os.path.join(args.out, "memory")
    memory, oracle = None, Oracle("v5")
    if args.memory == "txn":
        memory = TxnMemory(mem_dir, txn_log, policy=args.maintain_policy, layout=args.memory_layout,
                           granularity=args.maintain_granularity, verify=args.verify != "off",
                           extend_back=args.extend_back, budget_chars=budget, kinds=kinds)
    elif args.memory == "maintained":
        memory = RecordingMaintained(mem_dir, os.path.join(args.out, "maintain_log.jsonl"),
                                     policy=args.maintain_policy, layout=args.memory_layout,
                                     granularity=args.maintain_granularity, budget_chars=budget, kinds=kinds)
    elif args.memory == "board":
        memory = RecordingBoard(mem_dir, os.path.join(args.out, "board_log.jsonl"), publish="question",
                                verify=args.verify != "off", strict_joins=args.verify == "strict",
                                budget_chars=budget, kinds=kinds, placement="prefix")
        oracle = Oracle("plain", strict_joins=args.verify == "strict")
    extra = build_mechanisms(args.extra_mechanisms, args.out, args)

    traj_path = os.path.join(args.out, "trajectories.jsonl")
    write_lock = threading.Lock()
    counter = {"n": 0, "errors": 0}
    per_db = {}

    def make_llm(seed):
        if args.llm == "mock":
            from rr.mock import MockLLM
            llm = MockLLM({t["question"].strip(): dict(t) for t in tasks}, seed=seed)
            return _DelayLLM(llm, args.mock_delay_s) if args.mock_delay_s else llm
        return OpenAICompatLLM(args.base_url, args.model, temperature=args.temperature,
                               max_tokens=args.max_tokens, seed=seed)

    def run_db(db_id, db_tasks):
        t0 = time.perf_counter()
        coord = VersionCoordinator(db_id, db_path(args.engine, args.db_dir, db_id), os.path.join(args.out, "dbs"),
                                   mode=args.snapshot_mode, threads=args.db_threads,
                                   keep_snapshots=args.keep_snapshots, log_path=txn_log, log_lock=log_lock)
        if isinstance(memory, TxnMemory):
            memory.attach(coord)
        elif isinstance(memory, RecordingMaintained):
            coord.post_handlers.append(memory.announce)
        session = TxnSession(submit_at=args.submit_at, stale_policy=args.stale_policy, scope=args.stale_scope,
                             validate=args.validate, max_restarts=args.max_restarts, memory=memory,
                             oracle=oracle, log_path=txn_log, log_lock=log_lock)
        agents = []
        for i in range(args.agents):
            be = SnapshotBackend(coord, isolation=args.isolation, name=f"{db_id}:agent{i}")
            mechs = [session] + extra + ([memory] if memory is not None else [])
            agents.append(Agent(make_llm(args.seed + i), ToolEnv(be, max_rows=args.max_rows), mechs,
                                max_steps=args.max_steps, use_evidence=args.use_evidence))
        if args.inject_false and memory is not None:
            be = agents[0].tools.db
            be.begin()
            if isinstance(memory, TxnMemory):
                res = memory.inject(db_id, be, args.inject_false, args.seed)
            else:
                from rr.shared_board import inject_false
                res = inject_false(memory, db_id, be, args.inject_false, args.seed) \
                    if isinstance(memory, RecordingBoard) else []
            with open(os.path.join(args.out, "injected.jsonl"), "a", encoding="utf-8") as f:
                for r in res:
                    f.write(json.dumps(dict(r, db_id=db_id)) + "\n")

        # -- the change applier (CDC source) ----------------------------------------------------
        prog = {"started": 0, "done": False}
        cond = threading.Condition()
        pos_of = {int(t["question_id"]): i for i, t in enumerate(db_tasks)}
        stream = changes.get(db_id, [])
        applied = []

        def applier():
            period = float(args.change_trigger.split(":", 1)[1]) if args.change_trigger.startswith("period:") else None
            for k, ch in enumerate(stream):
                if period is not None:
                    with cond:
                        cond.wait_for(lambda: prog["done"], timeout=period)
                        if prog["done"]:
                            return
                else:
                    trig = ch.get("trigger_pos", pos_of.get(int(ch.get("before_qid", -1)), 10 ** 9))
                    with cond:
                        cond.wait_for(lambda: prog["done"] or prog["started"] >= trig)
                        if prog["done"]:
                            return
                    if args.change_delay_s:
                        time.sleep(args.change_delay_s)
                try:
                    v = coord.apply(ch)
                    applied.append({"id": ch.get("id"), "version": v, "t": round(time.perf_counter() - t0, 3),
                                    "started": prog["started"]})
                except Exception as e:  # noqa: BLE001
                    with log_lock:
                        with open(txn_log, "a", encoding="utf-8") as f:
                            f.write(json.dumps({"ev": "change_failed", "db_id": db_id, "id": ch.get("id"),
                                                "error": repr(e)}) + "\n")

        app_thread = threading.Thread(target=applier, daemon=True)
        app_thread.start()

        q = deque(enumerate(db_tasks))
        qlock = threading.Lock()

        def run_one(i, pos, task):
            agent = agents[i]
            be = agent.tools.db
            aborted = []
            attempt = 0
            while True:
                be.begin()
                if args.llm == "mock":  # the mock reads gold: give it the gold of its snapshot
                    inner = getattr(agent.llm, "llm", agent.llm)
                    inner.gold[task["question"].strip()]["gold_sql_target"] = coord.gold_at(
                        task["question_id"], be.version, task.get("gold_sql_target") or task["gold_sql"])
                if isinstance(memory, RecordingBoard):
                    memory._tl.agent = i
                try:
                    rec = agent.run(dict(task, _txn_attempt=attempt))
                    break
                except RestartQuestion as r:
                    aborted.append(r.info)
                    attempt += 1
            ev = exec_version(rec)
            tx = rec.get("txn", {})
            # score (and check the consumed facts) at the version the final SQL executed at
            score_v = ev if ev is not None else be.version
            if score_v != be.version and coord.mode == "copy" and coord.try_acquire(score_v):
                old, be.version = be.version, score_v  # move the pin to the execution version
                coord.release(old)
            score_v = be.version  # (txn mode, or a vacuumed version: score where the agent is)
            gold_now = coord.gold_at(task["question_id"], score_v, task.get("gold_sql_target") or task["gold_sql"])
            consumed = [c for c in consumed_for(rec, score_v) if c["kind"] != "echo"]
            with be.hold(advance=False):  # read_committed: stay on the execution version
                rec["online_score"] = score_now(be, gold_now, rec["pred_sql"])
                stale = [c["fid"] for c in consumed if not oracle.valid(c["fid"], c, be)]
            used = {c["fid"] for c in lineage(consumed, rec["pred_sql"])}
            stale_used = [f for f in stale if f in used]
            llm_s = sum(st["llm"]["latency_s"] for st in rec["steps"])
            rec.update(agent_id=i, order_in_db=pos, n_agents=args.agents, memory=args.memory,
                       gold_sql_now=gold_now, exec_version=ev, score_version=score_v,
                       restarts=len(aborted), aborted=aborted,
                       llm_s_total=round(llm_s + sum(a["llm_s"] for a in aborted), 4),
                       n_consumed=len(consumed), n_used=len(used), stale_injected=stale, stale_used=stale_used,
                       invariant_violation=bool(stale), invariant_violation_used=bool(stale_used),
                       mechanisms=f"{args.extra_mechanisms}|{args.memory}:{args.isolation}:{args.submit_at}:"
                                  f"{args.stale_policy}:{args.maintain_policy}:{args.snapshot_mode}")
            if stale:
                with log_lock:
                    with open(txn_log, "a", encoding="utf-8") as f:
                        f.write(json.dumps({"ev": "invariant_violation", "db_id": db_id, "qid": task["question_id"],
                                            "snapshot": tx.get("snapshot"), "exec_version": ev,
                                            "stale": stale, "stale_used": stale_used}) + "\n")
            with write_lock:
                with open(traj_path, "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(rec, default=str) + "\n")
                counter["n"] += 1
                print(f"[{counter['n']}] {db_id} q{task['question_id']} agent{i} {rec['status']} "
                      f"snap=v{tx.get('snapshot')} exec=v{ev} stale={len(stale)} restarts={len(aborted)} "
                      f"ok={rec['online_score']['correct']}", file=sys.stderr)

        def worker(i):
            while True:
                with qlock:
                    if not q:
                        return
                    pos, task = q.popleft()
                with cond:
                    prog["started"] += 1
                    cond.notify_all()
                try:
                    run_one(i, pos, task)
                except Exception as e:  # noqa: BLE001
                    with write_lock:
                        counter["errors"] += 1
                        with open(os.path.join(args.out, "errors.jsonl"), "a", encoding="utf-8") as f:
                            f.write(json.dumps({"question_id": task["question_id"], "db_id": db_id, "agent_id": i,
                                                "error": repr(e), "traceback": traceback.format_exc()}) + "\n")
                    print(f"HARNESS ERROR {db_id} q{task['question_id']} agent{i}: {e!r}", file=sys.stderr)

        with ThreadPoolExecutor(max_workers=args.agents) as ex:
            for fu in [ex.submit(worker, i) for i in range(args.agents)]:
                fu.result()
        with cond:
            prog["done"] = True
            cond.notify_all()
        app_thread.join()
        for ag in agents:
            ag.tools.db.release()
        per_db[db_id] = {"wall_s": round(time.perf_counter() - t0, 3), "changes_in_stream": len(stream),
                         "changes_applied": len(applied), "applied": applied, "head": coord.head,
                         "snapshots_vacuumed": coord.gc_removed,
                         "apply_s_mean": round(sum(coord.apply_s) / len(coord.apply_s), 4) if coord.apply_s else 0}
        coord.close()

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
    if memory is not None and hasattr(memory, "flush"):
        memory.flush()
    summary = summarize(traj_path) | {"wall_s": round(wall, 3), "per_db": per_db, "harness_errors": counter["errors"],
                                      "memory_stats": getattr(memory, "stats", None),
                                      "metrics_available": sampler.ok}
    with open(os.path.join(args.out, "run_summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=2, default=str)
    print(json.dumps({k: v for k, v in summary.items() if k != "per_db"}, indent=2, default=str), file=sys.stderr)
    if counter["errors"]:
        sys.exit(1)


def summarize(traj_path):
    recs = []
    if os.path.exists(traj_path):
        with open(traj_path, encoding="utf-8") as f:
            recs = [json.loads(ln) for ln in f if ln.strip()]
    n = len(recs)
    if not n:
        return {"records": 0}
    pt = sum((st["llm"]["prompt_tokens"] or 0) for r in recs for st in r["steps"]) + \
        sum(a["prompt_tokens"] for r in recs for a in r.get("aborted", []))
    ct = sum((st["llm"]["cached_tokens"] or 0) for r in recs for st in r["steps"]) + \
        sum(a["cached_tokens"] for r in recs for a in r.get("aborted", []))
    lags = [r["txn"]["head_at_end"] - r["exec_version"] for r in recs if r.get("exec_version") is not None]
    moved = [r for r in recs if r.get("exec_version") is not None and r["txn"].get("snapshot") is not None
             and r["exec_version"] != r["txn"]["snapshot"]]
    return {
        "records": n,
        "ex": round(sum(r["online_score"]["correct"] for r in recs) / n, 4),
        "llm_s_per_q": round(sum(r["llm_s_total"] for r in recs) / n, 4),
        "cache_hit_share": round(ct / pt, 4) if pt else None,
        "consumed_per_q": round(sum(r["n_consumed"] for r in recs) / n, 3),
        "stale_reads": sum(len(r["stale_injected"]) for r in recs),
        "stale_reads_used": sum(len(r["stale_used"]) for r in recs),
        "q_with_stale_read": sum(1 for r in recs if r["stale_injected"]),
        "invariant_violations": sum(1 for r in recs if r["invariant_violation"]),
        "invariant_violations_used": sum(1 for r in recs if r["invariant_violation_used"]),
        "restarts": sum(r["restarts"] for r in recs),
        "reverifies": sum(r["txn"].get("reverifies", 0) for r in recs),
        "validations_stale": sum(1 for r in recs for v in r["txn"].get("validations", []) if v["n_stale"]),
        "snapshots_lost": sum(r["txn"].get("snapshots_lost", 0) for r in recs),
        "q_exec_off_snapshot": len(moved),
        "freshness_lag_mean": round(sum(lags) / len(lags), 3) if lags else None,
    }


if __name__ == "__main__":
    main()
