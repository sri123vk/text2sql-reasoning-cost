"""Dispatcher: the client-side admission queue between agents and the LLM server.

Each agent LLM call goes through Dispatcher.acquire() (blocks until admitted) and
Dispatcher.release() (records the response). With a client-holding policy, at most `window`
requests are in flight, and optionally the estimated KV footprint of the in-flight set stays
under kv_budget_tokens (a shared prefix already in flight is counted once, so grouping by
database admits more requests into the same KV). When a slot frees, the waiting request with
the lowest policy key is admitted.

Congestion control (adaptive=True, needs a MetricsPoller): AIMD on the window. Shrink by 15%
when vLLM reports a server queue in two consecutive samples (waiting >= max(1, running/4)),
KV usage above kv_hi, or new preemptions; grow by one
when KV usage is below kv_lo and the client queue is not empty. Without metrics the window
is static.

ScheduledLLM wraps any LLM object with .chat(messages, **kw) (OpenAICompatLLM, MockLLM,
FakeEngineLLM). The driver sets .context = {db_id, qid, deadline} before each question.
"""
import itertools
import json
import threading
import time

from .policy import LengthPredictor, PrefixTracker, RequestMeta, est_tokens, infer_role, prefix_key


class _Ticket:
    __slots__ = ("meta", "event")

    def __init__(self, meta):
        self.meta = meta
        self.event = threading.Event()


class Dispatcher:
    def __init__(self, policy, window=None, kv_budget_tokens=None, adaptive=False, poller=None,
                 prefix_capacity_tokens=None, prefix_ttl_s=60.0, prefill_weight=0.03,
                 min_window=2, max_window=256, kv_hi=0.90, kv_lo=0.70, adapt_interval_s=1.0,
                 log_path=None, clock=time.monotonic):
        self.policy = policy
        self.window = window
        self.kv_budget = kv_budget_tokens
        self.adaptive = adaptive and poller is not None
        self.poller = poller
        self.prefill_weight = prefill_weight
        self.min_window, self.max_window = min_window, max_window
        self.kv_hi, self.kv_lo = kv_hi, kv_lo
        self.adapt_interval_s = adapt_interval_s
        self.clock = clock
        self.tracker = PrefixTracker(prefix_capacity_tokens, prefix_ttl_s)
        self.predictor = LengthPredictor()
        self.service = {}          # qid -> attained service (decode tokens + weighted prefill)
        self.waiting = []          # tickets
        self.inflight = {}         # req_id -> meta
        self.kv_inflight = 0.0
        self._seq = itertools.count()
        self._ids = itertools.count()
        self._lock = threading.Lock()
        self._log_lock = threading.Lock()
        self.log_path = log_path
        self._last_preempt = None
        self._queued_last = False
        self._stop = threading.Event()
        self._thread = None
        self.window_trace = []     # (t, window) changes
        self.stats = {"admitted": 0, "held": 0, "hot_admits": 0, "overtakes": 0}

    # -- lifecycle -----------------------------------------------------------------------
    def start(self):
        if self.adaptive and self._thread is None:
            if self.window is None:
                self.window = max(self.min_window, 8)
            self._thread = threading.Thread(target=self._adapt_loop, daemon=True)
            self._thread.start()
        return self

    def stop(self):
        self._stop.set()

    def new_meta(self, db_id, qid, step, messages, kw, deadline=None, mem_version=None, worker=None):
        role = infer_role(messages, kw, step)
        pk, ptok = prefix_key(db_id, messages, mem_version)
        mt = kw.get("max_tokens")
        pred = self.predictor.predict(role)
        if mt is not None:
            pred = min(pred, float(mt))
        now = self.clock()
        return RequestMeta(req_id=next(self._ids), db_id=db_id, qid=str(qid), step=step, role=role,
                           prefix_key=pk, prefix_tokens=ptok,
                           prompt_tokens=sum(est_tokens(m.get("content") or "") for m in messages),
                           pred_out=pred, arrival=now, seq=next(self._seq), deadline=deadline,
                           mem_version=mem_version, worker=worker)

    # -- admission -----------------------------------------------------------------------
    def _marginal_kv(self, m):
        shared = m.prefix_tokens if self.tracker.inflight.get(m.prefix_key, 0) > 0 else 0
        return m.prompt_tokens - shared + m.pred_out

    def _fits(self, m):
        if self.window is not None and len(self.inflight) >= self.window:
            return False
        if self.kv_budget is not None and self.inflight and \
                self.kv_inflight + self._marginal_kv(m) > self.kv_budget:
            return False
        return True

    def _admit(self, t, now, hot):
        m = t.meta
        m.admit, m.hot_at_admit = now, hot
        self.kv_inflight += self._marginal_kv(m)
        self.tracker.start(m.prefix_key, m.prefix_tokens, now)
        self.inflight[m.req_id] = m
        self.stats["admitted"] += 1
        self.stats["hot_admits"] += int(bool(hot))
        t.event.set()

    def _schedule(self):
        """Admit waiting requests in policy order while they fit. Called under self._lock."""
        if not self.waiting:
            return
        now = self.clock()
        scored = []
        for t in self.waiting:
            m = t.meta
            hot = self.tracker.hot(m.prefix_key, now)
            scored.append((self.policy.key(m, self.service.get(m.qid, 0.0), hot, now), t, hot))
        scored.sort(key=lambda x: x[0])
        admitted = set()
        oldest_seq = min(t.meta.seq for t in self.waiting)
        for key, t, hot in scored:
            if not self._fits(t.meta):
                if key[0] == 0 or (self.window is not None and len(self.inflight) >= self.window):
                    break  # a starving request blocks backfill; a full window ends the round
                continue   # does not fit the KV budget: let a smaller request backfill
            if t.meta.seq != oldest_seq:
                self.stats["overtakes"] += 1
            self._admit(t, now, hot)
            admitted.add(id(t))
        if admitted:
            self.waiting = [t for t in self.waiting if id(t) not in admitted]

    def acquire(self, meta):
        """Block until meta is admitted. Returns the vLLM priority to send (or None)."""
        t = _Ticket(meta)
        with self._lock:
            now = self.clock()
            hot = self.tracker.hot(meta.prefix_key, now)
            if self.policy.send_priority:
                meta.priority = self.policy.vllm_priority(meta, self.service.get(meta.qid, 0.0), hot, now)
            if not self.policy.client_hold:
                self._admit(t, now, hot)
            else:
                self.waiting.append(t)
                self._schedule()
                if not t.event.is_set():
                    self.stats["held"] += 1
        t.event.wait()
        return meta.priority

    def release(self, meta, resp=None, error=None):
        now = self.clock()
        with self._lock:
            self.inflight.pop(meta.req_id, None)
            self.kv_inflight = max(0.0, self.kv_inflight - self._marginal_kv_release(meta))
            self.tracker.end(meta.prefix_key, now)
            if resp is not None:
                ct = resp.completion_tokens or 0
                uncached = max(0, (resp.prompt_tokens or 0) - (resp.cached_tokens or 0))
                self.service[meta.qid] = self.service.get(meta.qid, 0.0) + ct + self.prefill_weight * uncached
            self._schedule()
        if resp is not None:
            self.predictor.observe(meta.role, resp.completion_tokens)
        if self.log_path:
            self._log(meta, resp, error, now)

    def _marginal_kv_release(self, m):
        # the shared prefix is freed with the last in-flight request that uses it
        shared = m.prefix_tokens if self.tracker.inflight.get(m.prefix_key, 0) > 1 else 0
        return m.prompt_tokens - shared + m.pred_out

    def program_end(self, qid):
        with self._lock:
            self.service.pop(str(qid), None)

    # -- congestion ----------------------------------------------------------------------
    def _adapt_loop(self):
        while not self._stop.wait(self.adapt_interval_s):
            self.adapt(self.poller.get())

    def adapt(self, snap):
        """One AIMD step from a metrics snapshot (public for tests)."""
        if not snap or self.window is None:
            return self.window
        with self._lock:
            pre = snap.get("preemptions")
            new_pre = pre is not None and self._last_preempt is not None and pre > self._last_preempt
            self._last_preempt = pre if pre is not None else self._last_preempt
            kv = snap.get("kv_usage")
            old = self.window
            # a server queue counts only if it persists for two samples and is not just requests
            # caught between arrival and the next engine step
            w = snap.get("waiting", 0) or 0
            queued = w >= max(1.0, 0.25 * (snap.get("running", 0) or 0))
            persistent = queued and self._queued_last
            self._queued_last = queued
            if persistent or (kv is not None and kv > self.kv_hi) or new_pre:
                self.window = max(self.min_window, int(self.window * 0.85))
            elif kv is not None and kv < self.kv_lo and self.waiting:
                self.window = min(self.max_window, self.window + 1)
            if self.window != old:
                self.window_trace.append((round(time.time(), 3), self.window))
            self._schedule()
            return self.window

    # -- logging -------------------------------------------------------------------------
    def _log(self, m, resp, error, now):
        rec = {"req_id": m.req_id, "qid": m.qid, "db_id": m.db_id, "worker": m.worker, "step": m.step,
               "role": m.role, "prefix_key": m.prefix_key, "mem_version": m.mem_version,
               "t_arrive": round(m.arrival, 4), "t_admit": round(m.admit, 4) if m.admit else None,
               "t_done": round(now, 4), "queue_s": round((m.admit or now) - m.arrival, 4),
               "service_s": round(now - (m.admit or now), 4), "pred_out": round(m.pred_out, 1),
               "prompt_tokens_est": m.prompt_tokens, "hot": m.hot_at_admit, "priority": m.priority,
               "deadline": m.deadline, "window": self.window}
        if resp is not None:
            rec.update(prompt_tokens=resp.prompt_tokens, completion_tokens=resp.completion_tokens,
                       cached_tokens=resp.cached_tokens, latency_s=round(resp.latency_s, 4),
                       ttft_s=getattr(resp, "ttft_s", None))
        if error is not None:
            rec["error"] = repr(error)[:300]
        with self._log_lock:
            with open(self.log_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec) + "\n")


class ScheduledLLM:
    """Drop-in LLM wrapper: every .chat() is admitted by the dispatcher first.

    context: {"db_id", "qid", "deadline" (dispatcher clock), "worker"}; set_context() resets the
    per-question step counter. version_fn(db_id) -> memory version (e.g. SharedBoard._version)."""

    def __init__(self, inner, dispatcher, worker=None, version_fn=None):
        self.inner = inner
        self.dispatcher = dispatcher
        self.worker = worker
        self.version_fn = version_fn
        self.context = {}
        self._step = 0
        self.q_stats = {"calls": 0, "queue_s": 0.0, "llm_s": 0.0}

    def __getattr__(self, name):  # model, temperature, ... of the wrapped client
        return getattr(self.inner, name)

    def set_context(self, db_id, qid, deadline=None):
        self.context = {"db_id": db_id, "qid": qid, "deadline": deadline}
        self._step = 0
        self.q_stats = {"calls": 0, "queue_s": 0.0, "llm_s": 0.0}

    def chat(self, messages, **kw):
        ctx = self.context
        db_id = ctx.get("db_id", "?")
        ver = self.version_fn(db_id) if self.version_fn else None
        meta = self.dispatcher.new_meta(db_id, ctx.get("qid", "?"), self._step, messages, kw,
                                        deadline=ctx.get("deadline"), mem_version=ver, worker=self.worker)
        self._step += 1
        prio = self.dispatcher.acquire(meta)
        if prio is not None:
            kw = dict(kw, extra=dict(kw.get("extra") or {}, priority=int(prio)))
        try:
            resp = self.inner.chat(messages, **kw)
        except Exception as e:
            self.dispatcher.release(meta, None, e)
            raise
        self.dispatcher.release(meta, resp)
        self.q_stats["calls"] += 1
        self.q_stats["queue_s"] += (meta.admit or meta.arrival) - meta.arrival
        self.q_stats["llm_s"] += resp.latency_s or 0.0
        resp.sched = {"queue_s": round((meta.admit or meta.arrival) - meta.arrival, 4), "role": meta.role,
                      "hot": meta.hot_at_admit, "priority": prio}
        return resp
