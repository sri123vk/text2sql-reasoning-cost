#!/usr/bin/env python3
"""Tests for rr/singleflight.py (C5: single-flight dedup of tool calls across agents).
Run: python tests/test_singleflight.py   (needs duckdb; MockLLM, no GPU).

1. Registry: N threads issue the same call at once -> it runs once, all get equal results.
2. Leader exception -> followers run the call themselves (no stuck waiters).
3. memo TTL: a later identical call is served from the cache until the TTL expires.
4. End to end: K concurrent Agents with MockLLM on the toy BIRD data (make_toy_bird.py +
   prepare_bird.py), all answering the same question; the backend is slowed so the calls
   overlap. Each list_tables / describe_table(T) runs once and every agent sees the same
   observation. Without the mechanism each runs K times.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)

from rr.agent import Agent  # noqa: E402
from rr.db import db_path, open_backend  # noqa: E402
from rr.mock import MockLLM  # noqa: E402
from rr.singleflight import SingleFlight, SingleFlightRegistry, normalize_key  # noqa: E402
from rr.tools import ToolEnv, ToolResult  # noqa: E402


def test_registry_concurrent(n=8):
    reg = SingleFlightRegistry()
    runs = Counter()
    barrier = threading.Barrier(n)
    out = [None] * n

    def fn():
        runs["x"] += 1
        time.sleep(0.2)
        return ToolResult("Tables: a, b", n_rows=2, db_queries=1, db_latency_s=0.2)

    def worker(i):
        barrier.wait()
        out[i] = reg.do("db", ("list_tables", ""), fn, who=i)

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert runs["x"] == 1, runs
    assert len({r.text for r, _ in out}) == 1
    served = Counter(info["served_by"] for _, info in out)
    assert served == {"db": 1, "singleflight": n - 1}, served
    assert len({id(r) for r, _ in out}) == n, "every caller must get its own copy"
    assert reg.stats["db"]["executed"] == 1 and reg.stats["db"]["shared_inflight"] == n - 1
    # a different database is a different key space
    reg.do("other", ("list_tables", ""), fn)
    assert runs["x"] == 2


def test_leader_exception(n=4):
    reg = SingleFlightRegistry(wait_timeout_s=5)
    calls = Counter()
    barrier = threading.Barrier(n)
    errors, results = [], []

    def fn():
        calls["n"] += 1
        time.sleep(0.15)
        if calls["n"] == 1:
            raise RuntimeError("leader died")
        return ToolResult("ok")

    def worker():
        barrier.wait()
        try:
            results.append(reg.do("db", ("run_sql", "SELECT 1"), fn))
        except RuntimeError as e:
            errors.append(e)

    ts = [threading.Thread(target=worker) for _ in range(n)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(errors) == 1 and len(results) == n - 1, (errors, results)
    assert all(r.text == "ok" and info.get("fallback") for r, info in results)


def test_memo_ttl():
    now = [100.0]
    reg = SingleFlightRegistry(memo_ttl_s=30, clock=lambda: now[0])
    runs = Counter()

    def fn():
        runs["n"] += 1
        return ToolResult(f"result {runs['n']}")

    r1, i1 = reg.do("db", ("describe_table", "t"), fn)
    now[0] += 10
    r2, i2 = reg.do("db", ("describe_table", "t"), fn)
    assert i1["served_by"] == "db" and i2["served_by"] == "memo" and r2.text == r1.text
    now[0] += 25  # 35 s after the first call: expired
    r3, i3 = reg.do("db", ("describe_table", "t"), fn)
    assert i3["served_by"] == "db" and runs["n"] == 2
    reg.invalidate("db")
    _, i4 = reg.do("db", ("describe_table", "t"), fn)
    assert i4["served_by"] == "db" and runs["n"] == 3
    # errors are never memoized
    reg2 = SingleFlightRegistry(memo_ttl_s=30, clock=lambda: now[0])
    reg2.do("db", ("run_sql", "bad"), lambda: ToolResult("Error: x", error=True))
    _, i5 = reg2.do("db", ("run_sql", "bad"), lambda: ToolResult("Error: x", error=True))
    assert i5["served_by"] == "db"


def test_normalize_key():
    class B:
        def resolve_table(self, n):
            return {"student": "Student"}.get(n.strip().lower())
    assert normalize_key("describe_table", " student", B()) == normalize_key("describe_table", "STUDENT ", B()) \
        == ("describe_table", "student")
    assert normalize_key("describe_table", "nosuch", B()) == ("describe_table", "nosuch")
    assert normalize_key("run_sql", "SELECT  a\nFROM t;") == normalize_key("run_sql", "SELECT a FROM t")
    assert normalize_key("run_sql", "SELECT 'A'") != normalize_key("run_sql", "SELECT 'a'")
    assert normalize_key("list_tables", "none") == normalize_key("list_tables", "")


class SlowCountingEnv(ToolEnv):
    """Counts real tool executions (shared counter across agents) and slows exploration
    so concurrent agents' identical calls are certain to overlap."""

    def __init__(self, backend, counter, lock, delay=0.25):
        super().__init__(backend)
        self.counter, self.lock, self.delay = counter, lock, delay

    def call(self, action, arg):
        with self.lock:
            self.counter[normalize_key(action, arg, self.db)] += 1
        if action in ("list_tables", "describe_table"):
            time.sleep(self.delay)
        return super().call(action, arg)


def build_toy(tmp):
    toy = os.path.join(tmp, "toy_bird")
    prep = os.path.join(tmp, "prep")
    py = sys.executable
    subprocess.run([py, os.path.join(HERE, "make_toy_bird.py"), toy], check=True, capture_output=True)
    subprocess.run([py, os.path.join(ROOT, "scripts", "prepare_bird.py"), "--bird-dir", toy, "--out-dir", prep],
                   check=True, capture_output=True)
    import json
    with open(os.path.join(prep, "tasks.json"), encoding="utf-8") as f:
        tasks = json.load(f)
    for t in tasks:
        t.setdefault("gold_sql", t.get("SQL"))
    return os.path.join(prep, "duckdb"), tasks


def run_agents(db_dir, tasks, task, k, mech):
    backend = open_backend("duckdb", db_path("duckdb", db_dir, task["db_id"]))
    for t in backend.tables():
        backend.columns(t)  # warm the catalog, as run_concurrent.py does
    counter, lock = Counter(), threading.Lock()
    llm_tasks = {t["question"].strip(): t for t in tasks}
    agents = [Agent(MockLLM(llm_tasks, seed=i), SlowCountingEnv(backend, counter, lock),
                    [mech] if mech else [], max_steps=10) for i in range(k)]
    barrier = threading.Barrier(k)
    recs = [None] * k

    def go(i):
        barrier.wait()
        recs[i] = agents[i].run(dict(task))

    ts = [threading.Thread(target=go, args=(i,)) for i in range(k)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return recs, counter


def test_agents_end_to_end(db_dir, tasks, k=6):
    # a question that needs two tables: list_tables, describe x2, value probe, draft, submit
    task = next(t for t in tasks if t["db_id"] == "school" and "Databases" in t["question"])
    base_recs, base_counts = run_agents(db_dir, tasks, task, k, None)
    assert base_counts[("list_tables", "")] == k, base_counts

    sf = SingleFlight(mode="dedup")
    recs, counts = run_agents(db_dir, tasks, task, k, sf)
    assert all(r["status"] == "submitted" for r in recs), [r["status"] for r in recs]
    explore = [key for key in counts if key[0] in ("list_tables", "describe_table")]
    assert explore, counts
    for key in explore:
        assert counts[key] == 1, (key, counts[key], dict(counts))
    # identical observations, and K-1 followers per shared exploration call
    for key in explore:
        obs, served = set(), Counter()
        for r in recs:
            for s in r["steps"]:
                if s["action"] == key[0] and normalize_key(s["action"], s["arg"], None)[0] == key[0] and \
                        (key[0] == "list_tables" or s["arg"].strip().lower() == key[1]):
                    obs.add(s["obs"])
                    served[s["tool"]["served_by"]] += 1
        assert len(obs) == 1, (key, obs)
        assert served == {"db": 1, "singleflight": k - 1}, (key, served)
    st = sf.stats[task["db_id"]]
    assert st["shared_inflight"] >= len(explore) * (k - 1), st
    assert all(r.get("singleflight", {}).get("shared_inflight", 0) >= 1 for r in recs
               if any(s["tool"]["served_by"] == "singleflight" for s in r["steps"]))
    followers = [s for r in recs for s in r["steps"] if s["tool"]["served_by"] == "singleflight"]
    assert all(s["tool"]["db_queries"] == 0 and "singleflight" in s for s in followers)
    # same predictions as without the mechanism (MockLLM is deterministic per seed)
    assert [r["pred_sql"] for r in recs] == [r["pred_sql"] for r in base_recs]
    return st


def test_agents_memo(db_dir, tasks):
    task = next(t for t in tasks if t["db_id"] == "shop" and "gold tier" in t["question"])
    sf = SingleFlight(mode="memo", ttl_s=600)
    recs1, c1 = run_agents(db_dir, tasks, task, 1, sf)
    recs2, c2 = run_agents(db_dir, tasks, task, 3, sf)  # later agents, same tables: memo hits
    explore2 = [key for key in c2 if key[0] in ("list_tables", "describe_table")]
    assert not explore2, f"memo should have served every exploration call: {dict(c2)}"
    memo_steps = [s for r in recs2 for s in r["steps"] if s["tool"]["served_by"] == "memo"]
    assert memo_steps
    first_obs = {s["action"] + s["arg"]: s["obs"] for s in recs1[0]["steps"]}
    for s in memo_steps:
        if s["action"] + s["arg"] in first_obs:
            assert s["obs"] == first_obs[s["action"] + s["arg"]]
    return sf.stats[task["db_id"]]


if __name__ == "__main__":
    test_registry_concurrent()
    test_leader_exception()
    test_memo_ttl()
    test_normalize_key()
    tmp = tempfile.mkdtemp()
    try:
        db_dir, tasks = build_toy(tmp)
        st = test_agents_end_to_end(db_dir, tasks)
        print("end-to-end dedup stats:", st)
        st2 = test_agents_memo(db_dir, tasks)
        print("end-to-end memo stats:", st2)
        print("all singleflight tests passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
