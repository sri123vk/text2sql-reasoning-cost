#!/usr/bin/env python3
"""Tests for rr/sched (Idea 4: reasoning-aware client-side scheduling). CPU only, no GPU.
Run: python tests/test_sched.py   (the end-to-end part needs duckdb, like test_singleflight.py)

Unit (deterministic, fake clock, no threads):
  role inference, length predictor, prefix warmth (in flight / TTL / LRU capacity),
  policy order: LAS, affinity with its bounded grouping delay, shortest predicted length,
  anti-starvation, deadlines; KV-budget accounting (a shared prefix is counted once);
  AIMD window; vLLM priority values; Prometheus parsing.
Fake engine (real time, scaled down): prefix-cache hit and its latency effect, LRU eviction
  under KV pressure, server-side priority order.
Closed-loop simulation on the fake engine: multi-database programs under KV pressure;
  affinity raises the prefix-hit share over LAS alone; LAS lowers mean program latency for
  mixed short/long programs.
Driver: the barrier idles workers on a straggler, work stealing does not; open-loop release.
HTTP: OpenAICompatLLM -> proxy (vllm_priority) -> FakeServer: priority forwarded, 'rr' stripped.
End to end: scripts/run_sched_bench.py --llm fake on the toy BIRD data under two policies;
  scored accuracy is identical; scripts/analysis/sched_report.py runs on the outputs.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

from rr.llm import LLMResponse, OpenAICompatLLM  # noqa: E402
from rr.sched import Dispatcher, ScheduledLLM, make_policy  # noqa: E402
from rr.sched.dispatcher import _Ticket  # noqa: E402
from rr.sched.driver import QuestionPool  # noqa: E402
from rr.sched.fake import FakeEngine, FakeEngineLLM, FakeServer, FixedTextLLM  # noqa: E402
from rr.sched.metrics import MetricsPoller, parse_prometheus, snapshot  # noqa: E402
from rr.sched.policy import LengthPredictor, PrefixTracker, infer_role  # noqa: E402
from rr.sched.proxy import make_proxy  # noqa: E402

PY = sys.executable


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def msgs(db="db1", n_obs=0, last="Observation: 3 rows", prev="Action: run_sql", sys_extra=""):
    m = [{"role": "system", "content": f"You answer questions about {db}. {sys_extra}" + "x" * 400},
         {"role": "user", "content": "Question: q"}]
    for _ in range(n_obs):
        m += [{"role": "assistant", "content": prev}, {"role": "user", "content": last}]
    return m


def resp(ct=10, pt=100, cached=0):
    return LLMResponse("x", pt, ct, cached, 0.1, "stop")


# ---------------------------------------------------------------------------------------
def test_roles():
    assert infer_role(msgs(), {"max_tokens": 1, "top_logprobs": 10}, 3) == "probe"
    assert infer_role(msgs(n_obs=1), {"prefill": "Action:"}, 2) == "action"
    assert infer_role(msgs(), {}, 0) == "first"
    assert infer_role(msgs(n_obs=1), {}, 1) == "after_ok_sql"
    assert infer_role(msgs(n_obs=1, last="Observation: Error: no column x"), {}, 1) == "after_error"
    assert infer_role(msgs(n_obs=1, prev="Action: describe_table"), {}, 1) == "thought"
    assert infer_role([{"role": "user", "content": "judge"}], {"max_tokens": 120}, 0) == "aux"


def test_length_predictor():
    lp = LengthPredictor(alpha=0.5)
    assert lp.predict("probe") == 1
    lp.observe("thought", 200)
    assert abs(lp.predict("thought") - 150) < 1e-9


def test_prefix_tracker():
    tr = PrefixTracker(capacity_tokens=1000, ttl_s=10)
    tr.start("a", 600, now=0)
    assert tr.hot("a", now=0)
    tr.end("a", now=1)
    assert tr.hot("a", now=5) and not tr.hot("a", now=20)  # TTL
    tr.start("b", 600, now=6)
    tr.end("b", now=6)
    assert not tr.hot("a", now=7) and tr.hot("b", now=7)  # a pushed out of the modelled KV pool


def _disp(policy, clock, **kw):
    pol = make_policy(policy, **{k: kw.pop(k) for k in list(kw) if k in
                                ("group_delay_s", "max_wait_s", "las_quantum", "aff_credit")})
    return Dispatcher(pol, clock=clock, **kw)


def _enqueue(d, meta):
    t = _Ticket(meta)
    with d._lock:
        d.waiting.append(t)
    return t


def _drain_order(d, blocker, tickets):
    """Window 1: release the blocker, then each admitted request in turn; return admission order."""
    order, cur = [], blocker
    names = {id(t.meta): n for n, t in tickets.items()}
    while True:
        d.release(cur, resp(ct=1, pt=1))
        nxt = [t for t in tickets.values() if t.event.is_set() and names[id(t.meta)] not in order]
        if not nxt:
            return order
        assert len(nxt) == 1, "window 1 admits one at a time"
        order.append(names[id(nxt[0].meta)])
        cur = nxt[0].meta


def test_las_order():
    c = Clock()
    d = _disp("las", c, window=1, las_quantum=100)
    d.service["long"] = 2000.0  # a program that already got a lot of service
    blocker = d.new_meta("db0", "b", 0, msgs("db0"), {})
    d.acquire(blocker)  # admitted at once (window empty)
    tk = OrderedDict()
    tk["long_call"] = _enqueue(d, d.new_meta("db1", "long", 5, msgs("db1"), {}))
    c.t += 0.1
    tk["new_call"] = _enqueue(d, d.new_meta("db2", "new", 0, msgs("db2"), {}))
    assert _drain_order(d, blocker, tk) == ["new_call", "long_call"]


def test_affinity_and_bounded_delay():
    c = Clock()
    d = _disp("aff_las", c, window=1, group_delay_s=2.0)
    blocker = d.new_meta("dbA", "b", 0, msgs("dbA"), {})
    d.acquire(blocker)  # dbA's prefix is now in flight (hot)
    tk = OrderedDict()
    tk["cold_B"] = _enqueue(d, d.new_meta("dbB", "q1", 0, msgs("dbB"), {}))
    c.t += 0.5
    tk["hot_A"] = _enqueue(d, d.new_meta("dbA", "q2", 0, msgs("dbA"), {}))
    assert _drain_order(d, blocker, tk) == ["hot_A", "cold_B"]
    # same, but the cold request has already waited longer than group_delay_s: no overtaking
    c2 = Clock()
    d2 = _disp("aff_las", c2, window=1, group_delay_s=2.0)
    blocker2 = d2.new_meta("dbA", "b", 0, msgs("dbA"), {})
    d2.acquire(blocker2)
    tk2 = OrderedDict()
    tk2["cold_B"] = _enqueue(d2, d2.new_meta("dbB", "q1", 0, msgs("dbB"), {}))
    c2.t += 0.5
    tk2["hot_A"] = _enqueue(d2, d2.new_meta("dbA", "q2", 0, msgs("dbA"), {}))
    c2.t += 2.0  # cold_B has now waited 2.5 s > group_delay_s
    assert _drain_order(d2, blocker2, tk2) == ["cold_B", "hot_A"]


def test_memory_version_changes_prefix():
    c = Clock()
    d = _disp("aff_las", c, window=1)
    m1 = d.new_meta("dbA", "q", 0, msgs("dbA"), {}, mem_version=1)
    m2 = d.new_meta("dbA", "q", 0, msgs("dbA"), {}, mem_version=2)
    assert m1.prefix_key != m2.prefix_key  # a new board version is a cold prefix


def test_length_aware():
    c = Clock()
    d = _disp("aff_las_len", c, window=1)
    blocker = d.new_meta("db0", "b", 0, msgs("db0"), {})
    d.acquire(blocker)
    tk = OrderedDict()
    tk["thought"] = _enqueue(d, d.new_meta("db1", "q1", 2, msgs("db1", n_obs=1, prev="Action: describe_table"), {}))
    c.t += 0.1
    tk["probe"] = _enqueue(d, d.new_meta("db2", "q2", 2, msgs("db2", n_obs=1), {"max_tokens": 1, "top_logprobs": 10}))
    assert _drain_order(d, blocker, tk) == ["probe", "thought"]
    # without length awareness the older request goes first
    c2 = Clock()
    d2 = _disp("aff_las", c2, window=1)
    b2 = d2.new_meta("db0", "b", 0, msgs("db0"), {})
    d2.acquire(b2)
    tk2 = OrderedDict()
    tk2["thought"] = _enqueue(d2, d2.new_meta("db1", "q1", 2, msgs("db1", n_obs=1, prev="Action: describe_table"), {}))
    c2.t += 0.1
    tk2["probe"] = _enqueue(d2, d2.new_meta("db2", "q2", 2, msgs("db2", n_obs=1), {"max_tokens": 1}))
    assert _drain_order(d2, b2, tk2) == ["thought", "probe"]


def test_starvation_and_deadline():
    c = Clock()
    d = _disp("las", c, window=1, max_wait_s=30, las_quantum=10)
    d.service["old"] = 10_000.0
    blocker = d.new_meta("db0", "b", 0, msgs("db0"), {})
    d.acquire(blocker)
    tk = OrderedDict()
    tk["starving"] = _enqueue(d, d.new_meta("db1", "old", 9, msgs("db1"), {}))
    c.t += 31
    tk["fresh"] = _enqueue(d, d.new_meta("db2", "new", 0, msgs("db2"), {}))
    assert _drain_order(d, blocker, tk) == ["starving", "fresh"]
    c2 = Clock()
    d2 = _disp("las", c2, window=1, las_quantum=10)
    d2.service["urgent"] = 10_000.0
    b2 = d2.new_meta("db0", "b", 0, msgs("db0"), {})
    d2.acquire(b2)
    tk2 = OrderedDict()
    tk2["fresh"] = _enqueue(d2, d2.new_meta("db2", "new", 0, msgs("db2"), {}))
    tk2["urgent"] = _enqueue(d2, d2.new_meta("db1", "urgent", 9, msgs("db1"), {}, deadline=c2.t + 1.0))
    assert _drain_order(d2, b2, tk2) == ["urgent", "fresh"]


def test_kv_budget_shared_prefix():
    c = Clock()
    d = _disp("aff_las", c, window=10, kv_budget_tokens=200)
    a1 = d.new_meta("dbA", "q1", 0, msgs("dbA"), {"max_tokens": 5})
    d.acquire(a1)
    used = d.kv_inflight
    a2 = d.new_meta("dbA", "q2", 0, msgs("dbA"), {"max_tokens": 5})  # same prefix: counted once
    b1 = d.new_meta("dbB", "q3", 0, msgs("dbB"), {"max_tokens": 5})
    assert d._marginal_kv(a2) < d._marginal_kv(b1)
    tb = _enqueue(d, b1)
    ta = _enqueue(d, a2)
    with d._lock:
        d._schedule()
    assert ta.event.is_set() and not tb.event.is_set(), (d.kv_inflight, used)
    d.release(a1, resp())
    d.release(a2, resp())
    assert tb.event.is_set()
    d.release(b1, resp())
    assert abs(d.kv_inflight) < 1e-6 and not d.inflight


def test_aimd_window():
    d = _disp("las", Clock(), window=16, min_window=2, max_window=32, kv_hi=0.9, kv_lo=0.7)
    assert d.adapt({"waiting": 3, "running": 8, "kv_usage": 0.5, "preemptions": 0}) == 16  # one sample: transient
    assert d.adapt({"waiting": 3, "running": 8, "kv_usage": 0.5, "preemptions": 0}) == 13  # persists
    assert d.adapt({"waiting": 0, "kv_usage": 0.95, "preemptions": 0}) == 11
    assert d.adapt({"waiting": 0, "kv_usage": 0.5, "preemptions": 1}) == 9  # new preemptions
    assert d.adapt({"waiting": 0, "kv_usage": 0.5, "preemptions": 1}) == 9  # queue empty: hold
    _enqueue(d, d.new_meta("db", "q", 0, msgs(), {}))
    assert d.adapt({"waiting": 0, "kv_usage": 0.5, "preemptions": 1}) == 10


def test_vllm_priority_field():
    class Rec:
        def __init__(self):
            self.kw = []

        def chat(self, messages, **kw):
            self.kw.append(kw)
            return resp(ct=300)

    d = _disp("vllm_priority", Clock(), las_quantum=100)
    inner = Rec()
    llm = ScheduledLLM(inner, d, worker=0)
    llm.set_context("db1", "q1")
    llm.chat(msgs("db1"), max_tokens=50)
    llm.chat(msgs("db1", n_obs=1), max_tokens=50)
    p = [k["extra"]["priority"] for k in inner.kw]
    assert p[1] > p[0], p  # more attained service -> later
    assert not d.waiting and d.stats["held"] == 0  # no client queue
    d2 = _disp("fcfs", Clock())
    inner2 = Rec()
    l2 = ScheduledLLM(inner2, d2)
    l2.set_context("db1", "q1")
    l2.chat(msgs("db1"))
    assert "extra" not in inner2.kw[0]


def test_prometheus_parse():
    txt = ('# HELP x\nvllm:num_requests_running{engine="0",model_name="m"} 3.0\n'
           'vllm:num_requests_running{engine="1",model_name="m"} 2.0\n'
           'vllm:gpu_cache_usage_perc{engine="0"} 45.0\n'
           'vllm:time_to_first_token_seconds_bucket{le="0.1"} 7\n'
           'vllm:time_to_first_token_seconds_sum 1.5\nvllm:time_to_first_token_seconds_count 10\n'
           'vllm:prefix_cache_hits_total 80\nvllm:prefix_cache_queries_total 100\n')
    raw = parse_prometheus(txt)
    assert raw["vllm:num_requests_running"] == 5.0
    assert "vllm:time_to_first_token_seconds_bucket" not in raw
    s = snapshot(raw)
    assert s["running"] == 5.0 and abs(s["kv_usage"] - 0.45) < 1e-9 and s["prefix_hits"] == 80


# ---------------------------------------------------------------------------------------
def test_fake_engine_prefix_cache_and_eviction():
    eng = FakeEngine(kv_capacity_tokens=4000, t_step=0.001, t_step_per_seq=0.0, t_prefill_tok=0.00005)
    try:
        p = "S" * 8000  # 2000 tokens
        r1 = eng.generate(p, 4)
        r2 = eng.generate(p + " more", 4)
        assert r1.cached_tokens == 0 and r2.cached_tokens >= 1984, (r1.cached_tokens, r2.cached_tokens)
        assert r2.latency_s < r1.latency_s  # prefill skipped
        eng.generate("T" * 8000, 4)  # another 2000-token prefix
        eng.generate("U" * 8000, 4)  # and another: the pool holds ~2 of them, so S is evicted
        r3 = eng.generate(p, 4)
        assert r3.cached_tokens == 0 and eng.c["evictions"] > 0
        assert parse_prometheus(eng.metrics_text())["vllm:prefix_cache_hits_total"] > 0
    finally:
        eng.close()


def test_fake_engine_priority_queue():
    eng = FakeEngine(max_num_seqs=1, t_step=0.01, t_step_per_seq=0.0, t_prefill_tok=0.0, policy="priority")
    try:
        blocker = eng.submit("b" * 100, 20)
        time.sleep(0.03)
        low = eng.submit("l" * 100, 2, priority=5)
        high = eng.submit("h" * 100, 2, priority=0)
        for r in (blocker, low, high):
            r.event.wait(5)
        assert high.t_done < low.t_done
    finally:
        eng.close()


# ---------------------------------------------------------------------------------------
def simulate(policy, programs, window=4, kv_tokens=12_000, kv_budget=None, prefix_cap=None, seed_gap=0.0,
             las_quantum=64):
    """Closed-loop programs on the fake engine. programs: list of (db, n_calls, out_tokens[,
    start_delay_s]). Returns (prefix-hit share, {program index: latency}, makespan)."""
    eng = FakeEngine(kv_capacity_tokens=kv_tokens, t_step=0.002, t_step_per_seq=0.0001, t_prefill_tok=0.00002)
    d = Dispatcher(make_policy(policy, group_delay_s=1.0, las_quantum=las_quantum), window=window,
                   kv_budget_tokens=kv_budget, prefix_capacity_tokens=prefix_cap).start()
    lat = {}
    lock = threading.Lock()

    def prog(i, db, n, out, delay=0.0):
        time.sleep(seed_gap * i + delay)
        llm = ScheduledLLM(FakeEngineLLM(eng, FixedTextLLM(out), out_scale=1.0), d, worker=i)
        llm.set_context(db, f"p{i}")
        t0 = time.perf_counter()
        history = [{"role": "system", "content": f"Schema and memory for {db}: " + (db * 2000)[:9000]},
                   {"role": "user", "content": f"Question {i}"}]
        for k in range(n):
            llm.chat(history)
            history = history + [{"role": "assistant", "content": f"step {k} of {i}"},
                                 {"role": "user", "content": "Observation: rows " * 5}]
        with lock:
            lat[i] = time.perf_counter() - t0
        d.program_end(f"p{i}")

    t0 = time.perf_counter()
    ths = [threading.Thread(target=prog, args=(i, *p)) for i, p in enumerate(programs)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    mk = time.perf_counter() - t0
    hit = eng.c["prefix_hits"] / max(1, eng.c["prefix_queries"])
    eng.close()
    return hit, lat, mk


def test_sim_affinity_raises_prefix_hits():
    # 48 one-call programs round-robin over 8 databases with ~2.3k-token prefixes; the KV pool
    # holds about 3 prefixes. Arrival order cycles the databases, so LAS alone (= FCFS here)
    # thrashes the LRU cache; affinity serves queued requests of a resident prefix first.
    progs = [(f"d{i % 8}", 1, 8) for i in range(48)]
    h_las, _, mk_las = simulate("las", progs, window=2, kv_tokens=8_000, seed_gap=0.0005)
    h_aff, _, mk_aff = simulate("aff_las", progs, window=2, kv_tokens=8_000, seed_gap=0.0005)
    print(f"  sim prefix-hit share: las {h_las:.3f}  aff_las {h_aff:.3f}; makespan {mk_las:.2f}s vs {mk_aff:.2f}s")
    assert h_aff > h_las + 0.15, (h_las, h_aff)


def test_sim_las_helps_short_programs():
    # 8 long programs (10 calls) start first; 4 short ones (2 calls) arrive 0.8 s later, when
    # the long ones have attained service. Same database, window 2. Request-level FCFS makes
    # each short call wait behind the long programs' calls; LAS serves the short ones first.
    from rr.sched.policy import Policy

    class WindowFCFS(Policy):  # the same client window, FCFS order (no LAS signal)
        name = "wfcfs"
        use_las = False

    import rr.sched.policy as pol
    pol.POLICIES["wfcfs"] = WindowFCFS
    progs = [("d0", 10, 40, 0.0)] * 8 + [("d0", 2, 40, 0.8)] * 4
    try:
        _, l_fcfs, _ = simulate("wfcfs", progs, window=2, kv_tokens=200_000, las_quantum=16)
        _, l_las, _ = simulate("las", progs, window=2, kv_tokens=200_000, las_quantum=16)
    finally:
        pol.POLICIES.pop("wfcfs", None)
    short = range(8, 12)
    s_fcfs = sum(l_fcfs[i] for i in short) / 4
    s_las = sum(l_las[i] for i in short) / 4
    m_fcfs, m_las = sum(l_fcfs.values()) / 12, sum(l_las.values()) / 12
    print(f"  sim short-program latency: window-FCFS {s_fcfs:.2f}s  LAS {s_las:.2f}s; "
          f"mean all {m_fcfs:.2f}s vs {m_las:.2f}s")
    assert s_las < 0.75 * s_fcfs, (s_fcfs, s_las)


# ---------------------------------------------------------------------------------------
def _run_pool(mode, durations, n_workers):
    by_db = OrderedDict((db, [{"question_id": f"{db}-{i}", "d": dur} for i, dur in enumerate(ds)])
                        for db, ds in durations.items())
    pool = QuestionPool(by_db, mode=mode)
    starts = {}

    def w(i):
        cur = None
        while True:
            g = pool.next(cur)
            if g is None:
                return
            db, task, _ = g
            cur = db
            starts[task["question_id"]] = time.monotonic()
            time.sleep(task["d"])
            pool.done(db)

    t0 = time.monotonic()
    ths = [threading.Thread(target=w, args=(i,)) for i in range(n_workers)]
    for t in ths:
        t.start()
    for t in ths:
        t.join()
    return time.monotonic() - t0, pool, starts


def test_driver_barrier_vs_steal():
    durs = OrderedDict([("a", [0.4, 0.05, 0.05, 0.05]), ("b", [0.05] * 8), ("c", [0.05] * 8)])
    mk_bar, p_bar, st_bar = _run_pool("barrier", durs, 4)
    mk_st, p_st, _ = _run_pool("steal", durs, 4)
    # barrier: nothing of b starts before a's straggler finishes
    assert min(st_bar[f"b-{i}"] for i in range(8)) >= st_bar["a-0"] + 0.38
    assert mk_st < mk_bar - 0.1, (mk_st, mk_bar)
    assert p_bar.idle_s > p_st.idle_s
    print(f"  driver makespan: barrier {mk_bar:.2f}s  steal {mk_st:.2f}s; idle {p_bar.idle_s:.2f}s vs {p_st.idle_s:.2f}s")


def test_driver_affinity_and_open_loop():
    by_db = OrderedDict([("a", [{"question_id": i} for i in range(3)]), ("b", [{"question_id": i} for i in range(3)])])
    pool = QuestionPool(by_db, mode="steal")
    db, _, _ = pool.next(None)
    assert pool.next(db)[0] == db  # keeps its database while it has work
    pool2 = QuestionPool(OrderedDict([("a", [{"question_id": 0}, {"question_id": 1}])]), arrival_rate_per_min=600, seed=1)
    t0 = time.monotonic()
    for _ in range(2):
        got = pool2.next(None)
        assert got is not None and time.monotonic() >= got[2] - 1e-3
        pool2.done("a")
    assert time.monotonic() - t0 > 0.01 and pool2.next(None) is None


# ---------------------------------------------------------------------------------------
def test_http_proxy_priority():
    eng = FakeEngine(t_step=0.001, t_step_per_seq=0.0, t_prefill_tok=0.0)
    srv = FakeServer(eng).start()
    disp = Dispatcher(make_policy("vllm_priority")).start()
    proxy = make_proxy(srv.base_url, disp, 0)
    t = threading.Thread(target=proxy.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{proxy.server_address[1]}/v1"
        llm = OpenAICompatLLM(base, "fake", max_tokens=8, retries=1, timeout_s=10)
        r = llm.chat(msgs("dbA"), extra={"rr": {"db_id": "dbA", "qid": "q1", "step": 0}})
        r2 = llm.chat(msgs("dbA"), extra={"rr": {"db_id": "dbA", "qid": "q1", "step": 1, "done": True}})
        assert r.text.startswith("Thought") and r2.cached_tokens > 0
        assert "rr" not in srv.bodies[-1] and "priority" in srv.bodies[-1]
        mp = MetricsPoller(base, None)
        s = mp.sample()
        assert s and s["prefix_hits"] > 0 and "kv_usage" in s
    finally:
        proxy.shutdown()
        proxy.server_close()
        srv.close()
        eng.close()


# ---------------------------------------------------------------------------------------
def test_bench_end_to_end(tmp):
    from test_singleflight import build_toy
    db_dir, tasks = build_toy(tmp)
    tpath = os.path.join(tmp, "tasks.json")
    with open(tpath, "w", encoding="utf-8") as f:
        json.dump(tasks, f)
    outs = {}
    for name, extra in (("fcfs_barrier", ["--policy", "fcfs", "--driver", "barrier"]),
                        ("aff_len_steal", ["--policy", "aff_las_len", "--driver", "steal", "--window", "3",
                                           "--slo-s", "30"]),
                        ("vprio_steal", ["--policy", "vllm_priority", "--driver", "steal"])):
        out = os.path.join(tmp, "runs", name)
        cmd = [PY, os.path.join(ROOT, "scripts", "run_sched_bench.py"), "--tasks", tpath, "--db-dir", db_dir,
               "--llm", "fake", "--agents", "4", "--memory", "shared", "--fake-time-scale", "0.05",
               "--metrics-interval", "0.2", "--out", out] + extra
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        assert p.returncode == 0, p.stderr[-3000:]
        p = subprocess.run([PY, os.path.join(ROOT, "scripts", "score.py"), "--run", out, "--db-dir", db_dir],
                           capture_output=True, text=True, timeout=300)
        assert p.returncode == 0, p.stderr[-2000:]
        with open(os.path.join(out, "scored.jsonl"), encoding="utf-8") as f:
            outs[name] = {json.loads(x)["question_id"]: json.loads(x)["correct"] for x in f if x.strip()}
        with open(os.path.join(out, "requests.jsonl"), encoding="utf-8") as f:
            reqs = [json.loads(x) for x in f]
        assert reqs and all("queue_s" in r and "role" in r for r in reqs)
        with open(os.path.join(out, "questions.jsonl"), encoding="utf-8") as f:
            assert sum(1 for _ in f) == len(tasks)
    assert outs["fcfs_barrier"] == outs["aff_len_steal"] == outs["vprio_steal"], outs  # accuracy unchanged
    rep = os.path.join(tmp, "sched.md")
    p = subprocess.run([PY, os.path.join(ROOT, "scripts", "analysis", "sched_report.py"),
                        os.path.join(tmp, "runs", "*"), "--out", rep], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr[-2000:]
    txt = open(rep, encoding="utf-8").read()
    assert "aff_las_len" in txt and "vs fcfs_barrier" in txt


if __name__ == "__main__":
    unit = [test_roles, test_length_predictor, test_prefix_tracker, test_las_order, test_affinity_and_bounded_delay,
            test_memory_version_changes_prefix, test_length_aware, test_starvation_and_deadline,
            test_kv_budget_shared_prefix, test_aimd_window, test_vllm_priority_field, test_prometheus_parse,
            test_fake_engine_prefix_cache_and_eviction, test_fake_engine_priority_queue,
            test_sim_affinity_raises_prefix_hits, test_sim_las_helps_short_programs,
            test_driver_barrier_vs_steal, test_driver_affinity_and_open_loop, test_http_proxy_priority]
    for fn in unit:
        fn()
        print("ok", fn.__name__)
    if "--no-e2e" not in sys.argv:
        tmp = tempfile.mkdtemp()
        try:
            test_bench_end_to_end(tmp)
            print("ok test_bench_end_to_end")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print("all sched tests passed")
