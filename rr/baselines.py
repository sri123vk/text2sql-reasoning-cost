"""Reuse baselines from related work, implemented on the same harness.

  semantic_cache   answer cache: if an earlier question on the same database is a
                   near-duplicate (word Jaccard >= min_sim) and its final query ran and
                   returned rows, submit that query at once without calling the LLM.
  workflow_memory  Agent Workflow Memory-style: after a question ends in a submit that
                   returned rows, the LLM writes a one or two line reusable workflow (tables,
                   joins, filter pattern, no literal values); the workflows of a database are
                   an append-only block in the system prompt. The LLM calls that build memory
                   are recorded in record['workflow_build'] so construction cost is counted.
Both are built from the agent's own results only (never gold).
"""
import threading

from .llm import LLMResponse
from .mechanisms import Mechanism, _words


def _ended_with_rows(record):
    steps = record["steps"]
    last = steps[-1] if steps else None
    return bool(last and last["action"] == "submit" and not last["tool"]["error"] and last["tool"]["n_rows"])


class SemanticCache(Mechanism):
    name = "semantic_cache"

    def __init__(self, min_sim=0.8):
        self.min_sim = min_sim
        self._cache = {}
        self._lock = threading.Lock()

    def task_context(self, task, state):
        qw = _words(task["question"])
        best, score = None, 0.0
        with self._lock:
            for e in self._cache.get(task["db_id"], []):
                j = len(qw & e["words"]) / max(1, len(qw | e["words"]))
                if j > score:
                    best, score = e, j
        if best is not None and score >= self.min_sim:
            state["cache_hit"] = {"from_qid": best["qid"], "sim": round(score, 3), "sql": best["sql"]}
        return "", []

    def wrap_llm(self, messages, call_next, task, state, **kw):
        hit = state.get("cache_hit")
        if hit and not state["steps"]:
            pre = kw.get("prefill") or ""
            full = "Action: submit\nAction Input: " + hit["sql"]
            return LLMResponse(full[len(pre):] if pre and full.startswith(pre) else full, 0, 0, 0, 0.0, "stop")
        return call_next(messages, **kw)

    def task_end(self, task, record, state):
        if state.get("cache_hit"):
            record["cache_hit"] = state["cache_hit"]
            return
        if _ended_with_rows(record):
            with self._lock:
                self._cache.setdefault(task["db_id"], []).append(
                    {"qid": task["question_id"], "words": _words(task["question"]), "sql": record["pred_sql"]})


class WorkflowMemory(Mechanism):
    name = "workflow_memory"
    PROMPT = ("Here is how a question about this database was answered.\nQuestion: {q}\nFinal SQL: {sql}\n\n"
              "Write a reusable workflow for similar questions in at most two lines: which tables to use, "
              "how to join them, and the filter or aggregation pattern. Use exact table and column names. "
              "Do not include the specific literal values of this question.")

    def __init__(self, max_chars=3000):
        self.max_chars = max_chars
        self._flows = {}
        self._lock = threading.Lock()

    def transform_messages(self, messages, task, state):
        block = state.get("workflow_block")
        if block is None:
            with self._lock:
                flows = list(self._flows.get(task["db_id"], []))
            used, lines = 0, []
            for f in flows:  # append-only; an entry that does not fit is skipped (stable)
                if used + len(f) <= self.max_chars:
                    lines.append("- " + f)
                    used += len(f)
            block = ("\n\nWorkflows that worked on this database before:\n" + "\n".join(lines)) if lines else ""
            state["workflow_block"] = block
        if not block:
            return messages
        return [{"role": "system", "content": messages[0]["content"] + block}] + messages[1:]

    def task_end(self, task, record, state):
        if not _ended_with_rows(record) or state.get("llm") is None:
            return
        try:
            r = state["llm"].chat([{"role": "user", "content": self.PROMPT.format(q=task["question"],
                                                                                 sql=record["pred_sql"])}],
                                  max_tokens=120)
        except Exception as e:  # noqa: BLE001
            record["workflow_build"] = {"error": repr(e)[:200]}
            return
        text = " ".join((r.text or "").split())[:400]
        record["workflow_build"] = {"latency_s": round(r.latency_s, 4), "prompt_tokens": r.prompt_tokens,
                                    "completion_tokens": r.completion_tokens, "text": text}
        if text:
            with self._lock:
                self._flows.setdefault(task["db_id"], []).append(text)
