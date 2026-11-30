"""Mechanisms aimed at the measured remaining waste in the combo configuration
(heldout v3 trajectories: generation is ~97% of LLM time, ~62 ms per output token;
81% of submits repeat the last successful run_sql verbatim, costing ~4 s/question;
79% of describe_table calls are for tables whose schema is already in the memory notes;
questions with >=3 tool errors are never correct).

  submit_draft   LOSSLESS. Generation stops when the model writes "Action: submit"; the
                 harness drafts the argument as the last query that ran without error and
                 checks it in one prefill pass (prompt logprobs): if every drafted token is
                 the model's greedy choice and the turn then ends, the turn is exactly what
                 greedy decoding would have written. Otherwise generation resumes where it
                 stopped. Saves decoding the copied SQL (one pass instead of ~1 per token).
  submit_gate    LOSSY. After a run_sql that returned rows, one 1-token probe with the turn
                 pre-filled with "Action:" reads P(submit). If P >= tau, the agent submits the
                 last query at once (no Thought, no copied SQL); otherwise the step runs as usual.
  think_before_sql  prompt: write a Thought only before run_sql; other actions go straight
                 to the Action line.
  trust_memory   prompt: do not describe a table whose columns the notes already list.
  loop_stop_strict  loop_stop plus: stop after 3 tool errors in a question (offline: no
                 correct answer lost on the v3 combo run).
"""
import math

from .agent import STOP
from .llm import LLMResponse
from .mechanisms import LoopStop, Mechanism


def _track_last_ok(step, state):
    if step["action"] == "run_sql" and not step["tool"]["error"]:
        state["last_ok_sql"] = step["arg"]
        state["last_ok_rows"] = step["tool"]["n_rows"]


def _strip_stop(text):
    for s in STOP:
        if text.endswith(s):
            return text[: -len(s)]
    return text


def _sum(*rs):
    rs = [r for r in rs if r is not None]
    out = rs[-1]
    out.latency_s = sum(r.latency_s for r in rs)
    out.completion_tokens = sum(r.completion_tokens for r in rs)
    out.prompt_tokens = sum(r.prompt_tokens for r in rs)
    out.cached_tokens = sum((r.cached_tokens or 0) for r in rs)
    return out


class SubmitDraft(Mechanism):
    name = "submit_draft"
    BOUND = "Action: submit"
    SEP = "\nAction Input: "

    def observe_step(self, task, step, state):
        _track_last_ok(step, state)

    @staticmethod
    def _draft_accepted(raw, draft_text):
        """True if every prompt token covering draft_text (at the end of the prompt) was
        the model's top choice (rank 1). Missing logprobs count as a rejection."""
        pl = (raw or {}).get("prompt_logprobs")
        if not pl:
            return False
        covered, i = 0, len(pl) - 1
        while i >= 0 and covered < len(draft_text):
            entry = pl[i]
            if not entry:
                return False
            # with prompt_logprobs=0 the entry holds only the actual prompt token
            vals = list(entry.values())
            if any(v.get("rank", 99) != 1 for v in vals):
                return False
            covered += len(vals[0].get("decoded_token") or "")
            i -= 1
        return covered >= len(draft_text)

    def wrap_llm(self, messages, call_next, task, state, **kw):
        last = state.get("last_ok_sql")
        if not last:
            return call_next(messages, **kw)
        pre = kw.get("prefill") or ""
        r1 = call_next(messages, **dict(kw, stop_override=STOP + [self.BOUND],
                                        extra={"include_stop_str_in_output": True}))
        text = r1.text
        if not text.endswith(self.BOUND):
            r1.text = _strip_stop(text)  # the model did not submit: same turn as a plain call
            return r1
        draft = self.SEP + last
        info = {"drafted": True, "accepted": False}
        try:
            r2 = call_next(messages, **dict(kw, prefill=pre + text + draft, max_tokens=4,
                                            extra={"prompt_logprobs": 0}))
        except RuntimeError as e:  # e.g. the server refuses prompt_logprobs: verification off
            info["verify_error"] = str(e)[:200]
            r2 = None
        ends = r2 is not None and r2.finish_reason == "stop" and _strip_stop(r2.text).strip() == ""
        if ends and self._draft_accepted(r2.raw, draft):
            info["accepted"] = True
            state["submit_draft_info"] = info
            out = _sum(r1, r2)
            out.text = text + draft
            out.completion_tokens = r1.completion_tokens + r2.completion_tokens
            return out
        # rejected: resume greedy generation exactly where the model stopped
        r3 = call_next(messages, **dict(kw, prefill=pre + text))
        state["submit_draft_info"] = info
        out = _sum(r1, r2, r3)
        out.text = text + r3.text
        return out

    def task_end(self, task, record, state):
        pass


class SubmitGate(Mechanism):
    name = "submit_gate"

    def __init__(self, tau=0.9):
        self.tau = tau

    def observe_step(self, task, step, state):
        _track_last_ok(step, state)

    def wrap_llm(self, messages, call_next, task, state, **kw):
        steps = state["steps"]
        last = steps[-1] if steps else None
        if not (last and last["action"] == "run_sql" and not last["tool"]["error"] and last["tool"]["n_rows"]):
            return call_next(messages, **kw)
        pre = kw.get("prefill") or ""
        probe_pre = pre if pre.strip().endswith("Action:") else pre + "Action:"
        try:
            probe = call_next(messages, **dict(kw, prefill=probe_pre, max_tokens=1, top_logprobs=10))
        except RuntimeError as e:  # the server refused the probe: behave as without the gate
            state["gate_info"] = {"probe_error": str(e)[:200]}
            return call_next(messages, **kw)
        p = 0.0
        for tok, lp in ((probe.top_logprobs or [[]])[0] if probe.top_logprobs else []):
            if tok.strip().lower().startswith("sub"):
                p += math.exp(lp)
        state["gate_info"] = {"p_submit": round(p, 4)}
        if p >= self.tau:
            full = "Action: submit\nAction Input: " + last["arg"]
            cont = full[len(pre):] if pre and full.startswith(pre) else full
            if pre and not full.startswith(pre):
                cont = full  # outer prefill is not "Action:": keep the whole turn
            state["gate_info"]["committed"] = True
            return LLMResponse(cont, probe.prompt_tokens, probe.completion_tokens, probe.cached_tokens,
                               probe.latency_s, "stop")
        r = call_next(messages, **kw)
        return _sum(probe, r)


class ThinkBeforeSQL(Mechanism):
    name = "think_before_sql"
    NOTE = ("\n\nWrite a Thought only before run_sql. For list_tables, describe_table and submit, "
            "start your reply directly with the Action line.")

    def transform_messages(self, messages, task, state):
        return [{"role": "system", "content": messages[0]["content"] + self.NOTE}] + messages[1:]


class TrustMemory(Mechanism):
    name = "trust_memory"
    NOTE = ("\n\nIf the notes already list a table's columns, do not call describe_table for that "
            "table; use the listed columns.")

    def transform_messages(self, messages, task, state):
        return [{"role": "system", "content": messages[0]["content"] + self.NOTE}] + messages[1:]


class LoopStopStrict(LoopStop):
    name = "loop_stop_strict"

    def __init__(self, max_total_errors=3, **kw):
        super().__init__(**kw)
        self.max_total_errors = max_total_errors

    def observe_step(self, task, step, state):
        super().observe_step(task, step, state)
        if step["tool"]["error"]:
            state["total_errors"] = state.get("total_errors", 0) + 1
            if state["total_errors"] >= self.max_total_errors and not state.get("stop"):
                state["stop"] = f"{state['total_errors']} tool errors"


_ACTION_PREFIX = (("sub", "submit"), ("run", "run_sql"), ("des", "describe_table"), ("list", "list_tables"))


def _action_dist(top):
    """Probability per action from the top logprobs of the first token after 'Action:'."""
    d = {}
    for tok, lp in top:
        t = tok.strip().lower()
        for pre, act in _ACTION_PREFIX:
            if t and (t.startswith(pre) or pre.startswith(t)) and len(t) >= 2:
                d[act] = d.get(act, 0.0) + math.exp(lp)
                break
    return d


class UncertaintyGatedThinking(Mechanism):
    """ugt: think only when the next action is uncertain.

    Before each turn (except right after a tool or format error, where the agent always
    thinks) one probe request pre-fills 'Action:' and asks for 1 token with top logprobs.
    It shares the prompt prefix with the real request, so the real request's prefill is
    served from the prefix cache. With p = probability of the most likely action:
      - submit after a run_sql that returned rows, p >= tau_submit: submit that query now
        (as submit_gate: no Thought, no copied SQL);
      - p >= tau for that action (tau_explore for list/describe, tau_run for run_sql):
        the turn is generated with 'Action:' pre-filled, i.e. without a Thought;
      - otherwise the turn is generated as usual, with a Thought.
    probe_only=True records the probe but always generates the usual turn (calibration
    on the design split)."""
    name = "ugt"

    def __init__(self, tau_run=0.95, tau_explore=0.8, tau_submit=0.9, probe_only=False):
        self.tau = {"run_sql": tau_run, "describe_table": tau_explore, "list_tables": tau_explore,
                    "submit": tau_submit}
        self.tau_submit = tau_submit
        self.probe_only = probe_only
        if probe_only:
            self.name = "ugt_probe"

    def observe_step(self, task, step, state):
        _track_last_ok(step, state)

    def wrap_llm(self, messages, call_next, task, state, **kw):
        steps = state["steps"]
        last = steps[-1] if steps else None
        if kw.get("prefill") or (last and (last["tool"]["error"] or last["action"] == "format_error")):
            return call_next(messages, **kw)
        try:
            probe = call_next(messages, **dict(kw, prefill="Action:", max_tokens=1, top_logprobs=10))
        except RuntimeError as e:  # the server refused the probe: think as usual
            state["ugt_info"] = {"mode": "think", "probe_error": str(e)[:200]}
            return call_next(messages, **kw)
        dist = _action_dist((probe.top_logprobs or [[]])[0] if probe.top_logprobs else [])
        act, p = max(dist.items(), key=lambda x: x[1]) if dist else (None, 0.0)
        info = {"action": act, "p": round(p, 4), "dist": {k: round(v, 4) for k, v in dist.items()}}
        state["ugt_info"] = info
        if self.probe_only or act is None:
            info["mode"] = "think"
            return _sum(probe, call_next(messages, **kw))
        ran_rows = last and last["action"] == "run_sql" and not last["tool"]["error"] and last["tool"]["n_rows"]
        if act == "submit" and p >= self.tau_submit and ran_rows:
            info["mode"] = "commit"
            return LLMResponse("Action: submit\nAction Input: " + last["arg"], probe.prompt_tokens,
                               probe.completion_tokens, probe.cached_tokens, probe.latency_s, "stop")
        if p >= self.tau.get(act, 1.1):
            info["mode"] = "no_thought"
            r = call_next(messages, **dict(kw, prefill="Action:"))
            r.text = "Action:" + r.text
            return _sum(probe, r)
        info["mode"] = "think"
        return _sum(probe, call_next(messages, **kw))


class TypedThoughts(Mechanism):
    """typed_thoughts: a slot-structured Thought made of names already in context (replaces
    short_thoughts' free sentence), so it is short and largely copyable by n-gram drafting."""
    name = "typed_thoughts"
    NOTE = ("\n\nWrite each Thought only as slots, using exact table and column names from the notes "
            "or earlier observations, e.g.\nThought: tables=<t1,t2>; cols=<c1,c2>; filter=<...>; "
            "next=<what this action checks>\nNo other words in the Thought.")

    def transform_messages(self, messages, task, state):
        return [{"role": "system", "content": messages[0]["content"] + self.NOTE}] + messages[1:]
