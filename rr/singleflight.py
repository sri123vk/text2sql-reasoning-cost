"""Scope 3 (C5): single-flight deduplication of tool calls across concurrent agents.

When several agents on the same database issue the same exploration call at overlapping
times (describe_table T, list_tables, a value probe SELECT DISTINCT c FROM T, or any
identical run_sql), only the first one (the leader) runs it; the others (followers) wait
for the leader's result and receive a copy. This is Go's singleflight.Group, or a
database's shared scan, applied at the agent's tool layer.

Variants (mechanism names):
  singleflight       in-flight dedup only. A call that arrives after the leader finished
                     runs again. Never serves anything a fresh call would not have returned
                     at about the same time.
  singleflight_memo  as above, plus a short TTL result cache: a call that matches one that
                     finished less than `ttl_s` ago is answered from it. The database is
                     read-only during a run, so the TTL only bounds memory and staleness for
                     evolving-database runs (on_change drops the database's entries).

Per step the agent records step['tool']['served_by'] = 'db' (leader / not shared),
'singleflight' (waited for an in-flight leader) or 'memo' (answered from the TTL cache);
followers report db_latency_s = 0 and db_queries = 0. step['singleflight'] adds the key,
the wait time and the leader's agent id; record['singleflight'] sums them per question.

Placement: put it LAST in the mechanism list (innermost, next to the database), so
per-agent mechanisms such as error_hints or dedup_actions still see every call.
Every caller gets its own copy of the ToolResult (error_hints edits res.text in place).

Registry scope: one registry per mechanism instance, keyed by db_id. run_concurrent.py
builds the extra mechanisms once and gives the same instances to every agent, so the
registry is process-wide for the run; run_agent.py does the same across its db workers.

What it can and cannot save (measured: database time is ~0.1% of a question's wall time):
dedup/memo save database work and avoid N identical scans when agents start together, but
almost no wall time, and no LLM time: the follower's LLM step that chose the action has
already been paid for, and an identical observation in another agent's prompt is not a
shared prefix (what precedes it differs), so vLLM's prefix cache does not reuse it.
LLM time is saved only if the follower never has to *decide* to explore, i.e. the result
reaches it before its next LLM step. Two designs for that (not implemented here):

  exploration claim  when agent A's describe_table(T) is in flight or finished within the
                     TTL, and agent B's next step would describe T, B gets the observation
                     appended to its current observation instead ("Schema of T, explored by
                     another agent: ..."), before it spends an LLM step on it. Needs a
                     prediction of B's next action, e.g. tables named in B's question/
                     evidence words or in B's last failed SQL (error_hints' parsing).

  exploration leader the first agent to touch a table (describe in flight, or a run_sql that
                     names it) publishes the describe output to the shared board at once,
                     bypassing the question/epoch publication policy for schema facts only
                     (they are true by construction, verify is a no-op for them). Agents
                     that are mid-question receive new schema facts appended to their next
                     observation (append-only, so their cached prompt prefix survives);
                     agents starting a question get them in the board's prefix block as
                     today. Saving = (describe steps of other agents that would have
                     followed) x (mean LLM step time). Measurable offline from a
                     run_concurrent trajectory: count describe_table(T) steps on T issued by
                     agent B after agent A's describe(T) finished. Risk: added context for
                     tables B never needed (cap: only tables matching B's question words).
"""
import dataclasses
import threading
import time

from .mechanisms import Mechanism
from .tools import ToolResult

SHAREABLE = ("list_tables", "describe_table", "run_sql")  # submit ends a task: never shared


def normalize_key(action, arg, backend=None):
    """Key that identifies 'the same call'. Whitespace is collapsed; case is kept in SQL
    (string literals are case-sensitive); describe_table uses the resolved table name."""
    if action == "list_tables":
        return ("list_tables", "")
    if action == "describe_table":
        name = None
        if backend is not None:
            try:
                name = backend.resolve_table(arg)
            except Exception:  # noqa: BLE001 - fall back to the raw argument
                name = None
        return ("describe_table", (name or arg.strip()).lower())
    sql = " ".join((arg or "").split()).rstrip(";").strip()
    return (action, sql)


class _Flight:
    __slots__ = ("event", "result", "exc", "leader", "t_start")

    def __init__(self, leader):
        self.event = threading.Event()
        self.result = None
        self.exc = None
        self.leader = leader
        self.t_start = time.perf_counter()


class SingleFlightRegistry:
    """Thread-safe per-database table of in-flight calls and (optionally) recent results."""

    def __init__(self, memo_ttl_s=None, clock=time.monotonic, wait_timeout_s=120.0):
        self.memo_ttl_s = memo_ttl_s
        self.clock = clock
        self.wait_timeout_s = wait_timeout_s
        self._lock = threading.Lock()
        self._inflight = {}   # (db_id, key) -> _Flight
        self._memo = {}       # (db_id, key) -> (t_done, ToolResult)
        self.stats = {}       # db_id -> counters

    def _bump(self, db_id, k, v=1):
        d = self.stats.setdefault(db_id, {"executed": 0, "shared_inflight": 0, "memo_hits": 0,
                                          "fallback_runs": 0, "wait_s": 0.0})
        d[k] += v

    def do(self, db_id, key, fn, who=None):
        """Run fn() once for concurrent callers with the same (db_id, key).
        Returns (ToolResult copy, info dict). info['served_by'] in db|singleflight|memo."""
        k = (db_id, key)
        with self._lock:
            if self.memo_ttl_s is not None and k in self._memo:
                t_done, res = self._memo[k]
                if self.clock() - t_done <= self.memo_ttl_s:
                    self._bump(db_id, "memo_hits")
                    return _copy(res), {"served_by": "memo", "wait_s": 0.0,
                                        "age_s": round(self.clock() - t_done, 4)}
                del self._memo[k]
            fl = self._inflight.get(k)
            leader = fl is None
            if leader:
                fl = self._inflight[k] = _Flight(who)
        if not leader:
            t0 = time.perf_counter()
            done = fl.event.wait(self.wait_timeout_s)
            waited = time.perf_counter() - t0
            if done and fl.exc is None:
                with self._lock:
                    self._bump(db_id, "shared_inflight")
                    self._bump(db_id, "wait_s", waited)
                return _copy(fl.result), {"served_by": "singleflight", "wait_s": round(waited, 5),
                                          "leader": fl.leader}
            # the leader failed (harness exception) or hung: run it ourselves, unshared
            with self._lock:
                self._bump(db_id, "fallback_runs")
            return fn(), {"served_by": "db", "wait_s": round(waited, 5), "fallback": True}
        try:
            res = fn()
        except BaseException as e:
            fl.exc = e
            with self._lock:
                self._inflight.pop(k, None)
            fl.event.set()
            raise
        fl.result = _copy(res)
        with self._lock:
            self._bump(db_id, "executed")
            self._inflight.pop(k, None)
            if self.memo_ttl_s is not None and not res.error:
                self._memo[k] = (self.clock(), fl.result)
        fl.event.set()
        return res, {"served_by": "db", "wait_s": 0.0}

    def invalidate(self, db_id):
        with self._lock:
            for k in [k for k in self._memo if k[0] == db_id]:
                del self._memo[k]


def _copy(res: ToolResult) -> ToolResult:
    return dataclasses.replace(res)


class SingleFlight(Mechanism):
    name = "singleflight"

    def __init__(self, mode="dedup", ttl_s=30.0, actions=SHAREABLE, registry=None,
                 wait_timeout_s=120.0):
        if mode not in ("dedup", "memo"):
            raise ValueError(f"unknown singleflight mode {mode!r}")
        self.mode = mode
        self.actions = set(actions)
        self.registry = registry or SingleFlightRegistry(
            memo_ttl_s=(ttl_s if mode == "memo" else None), wait_timeout_s=wait_timeout_s)
        if mode == "memo":
            self.name = "singleflight_memo"

    @property
    def stats(self):
        return self.registry.stats

    def wrap_tool(self, action, arg, call_next, task, state):
        if action not in self.actions:
            return call_next(action, arg)
        key = normalize_key(action, arg, state.get("backend"))
        who = state.get("agent_id", threading.current_thread().name)
        res, info = self.registry.do(task["db_id"], key, lambda: call_next(action, arg), who=who)
        if info["served_by"] != "db":
            res.served_by = info["served_by"]
            res.db_latency_s, res.db_queries = 0.0, 0
        state["_sf_info"] = dict(info, key=f"{key[0]}:{key[1][:120]}")
        return res

    def observe_step(self, task, step, state):
        info = state.pop("_sf_info", None)
        if info is None:
            return
        step["singleflight"] = info
        agg = state.setdefault("_sf_agg", {"shared_inflight": 0, "memo": 0, "wait_s": 0.0})
        if info["served_by"] == "singleflight":
            agg["shared_inflight"] += 1
        elif info["served_by"] == "memo":
            agg["memo"] += 1
        agg["wait_s"] = round(agg["wait_s"] + info.get("wait_s", 0.0), 5)

    def task_end(self, task, record, state):
        if state.get("_sf_agg"):
            record["singleflight"] = state["_sf_agg"]

    def on_change(self, db_id, change, backend):
        self.registry.invalidate(db_id)
