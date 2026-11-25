"""Mechanisms that act on the agent's reasoning itself (no database-side reuse).

  adaptive_thoughts  per-step thinking budget: after a successful exploration step
                     (list_tables, describe_table, or a query that returned rows while
                     no draft answer exists yet) the next turn is pre-filled with
                     "Action:", so the model picks its next action without a Thought.
                     Thoughts are kept after errors, after query results that need
                     judging, and on the first step.
  no_thoughts        every turn is pre-filled with "Action:" (the extreme: no Thoughts).
  branch_on_error    after a tool error, decode K candidate next turns in parallel from
                     the same (cached) prompt: the greedy one plus K-1 samples. Candidate
                     queries are executed; the greedy turn is kept if its query runs,
                     otherwise the first sample whose query runs and returns rows.
                     Spends parallel width to avoid sequential error-recovery steps.
                     LLM time of the step is the slowest candidate (they run together).
  plan_cache         trajectory reuse: the final SQL of the most similar earlier
                     question on the same database (by question words), kept only if
                     it ran and returned rows, is shown with the new question as an
                     example. Built from the agent's own results only (never gold).
"""
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from .agent import parse_action
from .mechanisms import Mechanism, _words


class AdaptiveThoughts(Mechanism):
    name = "adaptive_thoughts"
    PREFILL = "Action:"

    def __init__(self, always=False):
        self.always = always
        if always:
            self.name = "no_thoughts"

    def prefill(self, task, state):
        if self.always:
            return self.PREFILL
        steps = state["steps"]
        if not steps:
            return None
        last = steps[-1]
        if last["tool"]["error"] or last["action"] == "format_error":
            return None
        if last["action"] in ("list_tables", "describe_table"):
            return self.PREFILL
        if last["action"] == "run_sql" and last["tool"]["n_rows"]:
            # a value probe (SELECT DISTINCT ...) is exploration; anything else is a draft
            # whose result the model should judge before submitting
            arg = " ".join((last.get("arg") or "").split()).upper()
            if arg.startswith("SELECT DISTINCT") and " JOIN " not in arg and " WHERE " not in arg:
                return self.PREFILL
        return None


class BranchOnError(Mechanism):
    name = "branch_on_error"

    def __init__(self, k=4, temperature=0.7, always=False):
        self.k = k
        self.temperature = temperature
        self.always = always
        if always:
            self.name = "branch_always"

    def _ok(self, text, db):
        """(runs, n_rows) for a candidate turn's query; non-query actions count as running."""
        p = parse_action(text.strip())
        if p is None:
            return False, 0
        _, action, arg = p
        if action not in ("run_sql", "submit"):
            return True, 1
        r = db.execute(arg, max_rows=1, timeout_s=10)
        return (not r.error), len(r.rows or [])

    def wrap_llm(self, messages, call_next, task, state, **kw):
        steps = state["steps"]
        trigger = self.always or (steps and steps[-1]["tool"]["error"])
        if not trigger:
            return call_next(messages, **kw)
        qid = task["question_id"]
        jobs = [dict(kw)] + [dict(kw, temperature=self.temperature, seed=1000 * (i + 1) + len(steps) + qid)
                             for i in range(self.k - 1)]
        with ThreadPoolExecutor(max_workers=self.k) as ex:
            resps = list(ex.map(lambda j: call_next(messages, **j), jobs))
        db = state["backend"]
        pre = kw.get("prefill") or ""
        checks = [self._ok(pre + r.text, db) for r in resps]
        pick = 0
        if not checks[0][0]:
            ranked = [i for i in range(1, len(resps)) if checks[i][0] and checks[i][1]] + \
                     [i for i in range(1, len(resps)) if checks[i][0]]
            if ranked:
                pick = ranked[0]
        chosen = resps[pick]
        state["branch_info"] = {
            "k": self.k, "picked": pick, "runs": [c[0] for c in checks], "rows": [c[1] for c in checks],
            "completion_tokens": [r.completion_tokens for r in resps],
            "latency_s": [round(r.latency_s, 4) for r in resps]}
        # the step's cost: slowest candidate (wall time), all generated tokens
        chosen.latency_s = max(r.latency_s for r in resps)
        chosen.completion_tokens = sum(r.completion_tokens for r in resps)
        return chosen


class PlanCache(Mechanism):
    name = "plan_cache"

    def __init__(self, store_dir, min_overlap=0.3):
        self.store_dir = store_dir
        self.min_overlap = min_overlap
        self._plans = {}
        self._lock = threading.Lock()
        os.makedirs(store_dir, exist_ok=True)

    def _get(self, db_id):
        with self._lock:
            return self._plans.setdefault(db_id, [])

    def task_context(self, task, state):
        plans = self._get(task["db_id"])
        qw = _words(task["question"])
        best, score = None, 0.0
        for p in plans:
            pw = set(p["words"])
            j = len(qw & pw) / max(1, len(qw | pw))
            if j > score:
                best, score = p, j
        if best is None or score < self.min_overlap:
            return "", []
        state["plan_used"] = {"from_qid": best["qid"], "overlap": round(score, 3)}
        note = ("A similar earlier question on this database was:\n" + best["question"] +
                "\nIts final SQL ran and returned rows (it may not answer this question):\n" + best["sql"])
        return note, [f"plan:{best['qid']}"]

    def task_end(self, task, record, state):
        if state.get("plan_used"):
            record["plan_used"] = state["plan_used"]
        steps = record["steps"]
        last = steps[-1] if steps else None
        if not (last and last["action"] == "submit" and not last["tool"]["error"] and last["tool"]["n_rows"]):
            return
        plans = self._get(task["db_id"])
        with self._lock:
            plans.append({"qid": task["question_id"], "question": task["question"],
                          "words": sorted(_words(task["question"])), "sql": record["pred_sql"]})
            with open(os.path.join(self.store_dir, f"{task['db_id']}.json"), "w", encoding="utf-8",
                      newline="\n") as f:
                json.dump(plans, f, indent=1)
