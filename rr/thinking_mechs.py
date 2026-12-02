"""Mechanisms that switch a reasoning model's native thinking per step (Qwen3 behind vLLM with
--reasoning-parser qwen3; see docs/qwen3_notes.md and docs/research/generality.md section 2.4).

The ReAct protocol is unchanged: the visible turn is still 'Thought: / Action: / Action Input:'.
What changes is the hidden reasoning block before it, set per request through
chat_template_kwargs={"enable_thinking": ...} (rr/llm.py). The reasoning text never enters the
conversation history (the agent appends only the content), which is also what the Qwen3 chat
template does with earlier assistant turns.

  think_off       enable_thinking=False on every step (the "instruct" baseline, arm T0).
  think_on        enable_thinking=True on every step (arm T1/T2 with memory).
  think_budget    thinking on, capped at --think-budget reasoning tokens per step (arm T3).
                  mode "server": vLLM's per-request thinking_token_budget (vLLM forces the end of
                  thinking at the budget). mode "client": max_tokens = budget; if the step runs
                  out, the turn is continued from a prefill that closes the think block with a
                  short "budget exceeded" sentence, so the model must act now. mode "auto"
                  (default): server, falling back to client for good if the server refuses the
                  field (HTTP 4xx).
  ugt_think       UGT (rr/submit_mechs.py) with native thinking as the switch (arm T4). The same
                  1-token probe ('Action:' pre-filled, top logprobs) gives the next action's
                  probability p. Confident (p >= tau for that action): the step runs with
                  enable_thinking=False (the model still writes its one-line Thought).
                  Uncertain, or right after a tool/format error: enable_thinking=True.
                  Confident submit after a run_sql that returned rows: submit that query at once
                  (as UGT; --think-ugt-no-commit turns this off). The Qwen3 template renders a
                  pre-filled assistant turn after an empty think block, so the probe prompt is
                  the thinking-off prompt plus 'Action:': the thinking-off step reuses the
                  probe's whole prefix from the prefix cache, the thinking-on step all but the
                  last few tokens.
  think_mem_gate  thinking only when verified memory does not cover the step (master agenda
                  project 4). The step is first drafted with thinking off (cheap: one short
                  turn). The draft is kept if it is covered:
                    - list_tables / describe_table: exploration, nothing to reason about;
                    - run_sql: every table it reads has its columns in the notes (db_memory /
                      db_memory_v5 schema facts, taken from earlier observations) or was
                      described in this question, and the query runs without error on the
                      database (checked here, 1 row, 10 s);
                    - submit: it resubmits the last query that ran in this question and returned
                      rows (the result the model saw).
                  Otherwise (and always after a tool or format error) the draft is dropped and
                  the step is generated with thinking on (optionally capped, --think-budget).
                  The dropped draft's tokens are counted in the step's cost.

Per step the mechanism records step["think"] = {mode, thinking, reasoning_tokens,
reasoning_tokens_source, reasoning_chars, stop_in_reasoning, finish_reason, ...} and the
reasoning text (first keep_reasoning_chars characters) as step["reasoning"]. Use one thinking
mechanism per run; put it first in the mechanism list (outermost) so every inner call carries
its chat_template_kwargs.
"""
import re
import threading

from . import sqlutil
from .agent import parse_action
from .llm import LLMResponse
from .mechanisms import Mechanism
from .submit_mechs import _action_dist, _track_last_ok

BUDGET_NOTE = "I have reached my thinking budget, so I will act now with what I have."

# a schema line in the notes or a schema block: '- name(col type, ...)' or 'name(col ...)'
_SCHEMA_LINE = re.compile(r'^(?:-\s+)?("(?:[^"]|"")+"|[A-Za-z_][\w$]*)\(', re.M)


def _ctk(kw, think):
    d = dict(kw.get("chat_template_kwargs") or {})
    d["enable_thinking"] = bool(think)
    return d


def _sum(*rs):
    """Cost of several calls that made one step: tokens and latency add up (sequential calls);
    the text and the other fields are the last call's."""
    rs = [r for r in rs if r is not None]
    out = rs[-1]
    out.latency_s = sum(r.latency_s for r in rs)
    out.completion_tokens = sum(r.completion_tokens for r in rs)
    out.prompt_tokens = sum(r.prompt_tokens for r in rs)
    out.cached_tokens = sum((r.cached_tokens or 0) for r in rs)
    rt = [r.reasoning_tokens for r in rs if getattr(r, "reasoning_tokens", None) is not None]
    if rt:
        out.reasoning_tokens = sum(rt)
        if len(rt) > 1:
            out.reasoning_tokens_source = "sum"
    return out


def _known_tables(messages, state):
    """Lower-cased tables whose columns the agent has seen: schema lines in the system prompt
    and first user message (memory notes, schema blocks) and this question's describe calls."""
    text = "\n".join(m.get("content") or "" for m in messages[:2])
    known = {sqlutil.unquote(m.group(1)).replace('""', '"').lower() for m in _SCHEMA_LINE.finditer(text)}
    for s in state["steps"]:
        if s["action"] == "describe_table" and not s["tool"]["error"] and s.get("arg"):
            known.add(sqlutil.unquote(s["arg"]).lower())
    return known


class ThinkingMechanism(Mechanism):
    """Base: per-step thinking switch, records what each step did."""
    name = "think_base"

    def __init__(self, keep_reasoning_chars=4000):
        self.keep_reasoning_chars = keep_reasoning_chars

    # -- calls ---------------------------------------------------------------------
    def _call(self, call_next, messages, kw, think, budget=None, max_tokens=None):
        k = dict(kw, chat_template_kwargs=_ctk(kw, think))
        if budget is not None:
            k["thinking_token_budget"] = int(budget)
        if max_tokens is not None:
            k["max_tokens"] = int(max_tokens)
        return call_next(messages, **k)

    def _finish(self, state, resp, info):
        info.setdefault("thinking", bool(getattr(resp, "thinking", None)))
        info.update(reasoning_tokens=getattr(resp, "reasoning_tokens", None),
                    reasoning_tokens_source=getattr(resp, "reasoning_tokens_source", None),
                    reasoning_chars=len(resp.reasoning or "") if getattr(resp, "reasoning", None) else 0,
                    stop_in_reasoning=bool(getattr(resp, "stop_in_reasoning", False)),
                    finish_reason=resp.finish_reason)
        state["_think"] = (info, getattr(resp, "reasoning", None))
        return resp

    # -- hooks ---------------------------------------------------------------------
    def wrap_llm(self, messages, call_next, task, state, **kw):
        if kw.get("prefill"):  # another mechanism pre-filled the turn: it cannot think anyway
            r = self._call(call_next, messages, kw, False)
            return self._finish(state, r, {"mode": "prefill", "thinking": False})
        return self.step(messages, call_next, task, state, kw)

    def step(self, messages, call_next, task, state, kw):
        raise NotImplementedError

    def observe_step(self, task, step, state):
        got = state.pop("_think", None)
        if got:
            info, reasoning = got
            step["think"] = info
            if reasoning and self.keep_reasoning_chars:
                step["reasoning"] = reasoning[: self.keep_reasoning_chars]
        _track_last_ok(step, state)

    def task_end(self, task, record, state):
        th = [s.get("think") or {} for s in record["steps"]]
        record["think_summary"] = {
            "mechanism": self.name,
            "steps_thinking": sum(1 for t in th if t.get("thinking")),
            "steps": len(th),
            "reasoning_tokens": sum(t.get("reasoning_tokens") or 0 for t in th),
            "stop_in_reasoning": sum(1 for t in th if t.get("stop_in_reasoning")),
        }


class ThinkFixed(ThinkingMechanism):
    """think_on / think_off."""

    def __init__(self, on, **kw):
        super().__init__(**kw)
        self.on = on
        self.name = "think_on" if on else "think_off"

    def step(self, messages, call_next, task, state, kw):
        r = self._call(call_next, messages, kw, self.on)
        return self._finish(state, r, {"mode": "on" if self.on else "off", "thinking": self.on})


class ThinkBudget(ThinkingMechanism):
    name = "think_budget"

    def __init__(self, budget=512, mode="auto", note=BUDGET_NOTE, **kw):
        super().__init__(**kw)
        if mode not in ("auto", "server", "client"):
            raise ValueError(f"think_budget mode must be auto, server or client, not {mode!r}")
        self.budget = int(budget)
        self.mode = mode
        self.note = note
        self._lock = threading.Lock()
        self.fell_back = None  # the server's refusal, once mode auto switched to client

    def budgeted_call(self, messages, call_next, kw, info):
        """One thinking step under the budget; fills info, returns the step's response."""
        mode = self.mode
        if mode in ("auto", "server"):
            try:
                r = self._call(call_next, messages, kw, True, budget=self.budget)
                info["budget_mode"] = "server"
                rt = getattr(r, "reasoning_tokens", None)
                if rt is not None and rt > 1.2 * self.budget + 16:
                    info["budget_ignored"] = True  # the server accepted the field but did not cap
                return r
            except RuntimeError as e:
                if mode == "server" or "HTTP 4" not in str(e):
                    raise
                with self._lock:
                    self.mode, self.fell_back = "client", str(e)[:300]
                info["budget_fallback"] = str(e)[:200]
        return self._client_budget(messages, call_next, kw, info)

    def _client_budget(self, messages, call_next, kw, info):
        info["budget_mode"] = "client"
        r1 = self._call(call_next, messages, kw, True, max_tokens=self.budget)
        if r1.finish_reason != "length":
            return r1
        reasoning, content = (r1.reasoning or "").strip("\n"), r1.text
        if content.strip():
            # thinking ended inside the budget, the turn itself was cut: continue the turn
            pre = "<think>\n" + reasoning + "\n</think>\n\n" + content
            info["budget_continued"] = "content"
        else:
            pre = "<think>\n" + reasoning + "\n\n" + self.note + "\n</think>\n\n"
            info["budget_exceeded"] = True
        r2 = self._call(call_next, messages, dict(kw, prefill=pre), False)
        text = content + r2.text
        out = _sum(r1, r2)
        out.text, out.reasoning, out.thinking = text, r1.reasoning, True
        return out

    def step(self, messages, call_next, task, state, kw):
        info = {"mode": "budget", "thinking": True, "budget": self.budget}
        r = self.budgeted_call(messages, call_next, kw, info)
        return self._finish(state, r, info)


class UGTThink(ThinkingMechanism):
    name = "ugt_think"

    def __init__(self, tau_run=0.95, tau_explore=0.8, tau_submit=0.9, commit=True, probe_only=False,
                 budget=None, budget_mode="auto", **kw):
        super().__init__(**kw)
        self.tau = {"run_sql": tau_run, "describe_table": tau_explore, "list_tables": tau_explore,
                    "submit": tau_submit}
        self.tau_submit = tau_submit
        self.commit = commit
        self.probe_only = probe_only
        if probe_only:
            self.name = "ugt_think_probe"
        self.budgeter = ThinkBudget(budget, budget_mode) if budget else None

    def _think(self, messages, call_next, kw, info):
        if self.budgeter:
            return self.budgeter.budgeted_call(messages, call_next, kw, info)
        return self._call(call_next, messages, kw, True)

    def step(self, messages, call_next, task, state, kw):
        steps = state["steps"]
        last = steps[-1] if steps else None
        if last and (last["tool"]["error"] or last["action"] == "format_error"):
            info = {"mode": "think_after_error", "thinking": True}
            return self._finish(state, self._think(messages, call_next, kw, info), info)
        try:
            probe = self._call(call_next, messages, dict(kw, prefill="Action:", max_tokens=1, top_logprobs=10),
                               False)
        except RuntimeError as e:  # the server refused the probe: think as usual
            info = {"mode": "think", "thinking": True, "probe_error": str(e)[:200]}
            return self._finish(state, self._think(messages, call_next, kw, info), info)
        dist = _action_dist((probe.top_logprobs or [[]])[0] if probe.top_logprobs else [])
        act, p = max(dist.items(), key=lambda x: x[1]) if dist else (None, 0.0)
        info = {"action": act, "p": round(p, 4), "dist": {k: round(v, 4) for k, v in dist.items()},
                "probe_tokens": probe.completion_tokens}
        # the agent copies state["ugt_info"] into step["ugt_info"]: scripts/calibrate_ugt.py
        # reads a ugt_think_probe run exactly as it reads a ugt_probe run
        state["ugt_info"] = {k: info[k] for k in ("action", "p", "dist")}
        ran_rows = bool(last and last["action"] == "run_sql" and not last["tool"]["error"] and last["tool"]["n_rows"])
        if not self.probe_only and act is not None:
            if self.commit and act == "submit" and p >= self.tau_submit and ran_rows:
                info.update(mode="commit", thinking=False)
                r = LLMResponse("Action: submit\nAction Input: " + last["arg"], probe.prompt_tokens,
                                probe.completion_tokens, probe.cached_tokens, probe.latency_s, "stop",
                                reasoning_tokens=0, reasoning_tokens_source="none", thinking=False)
                return self._finish(state, r, info)
            if p >= self.tau.get(act, 1.1):
                info.update(mode="no_think", thinking=False)
                return self._finish(state, _sum(probe, self._call(call_next, messages, kw, False)), info)
        info.update(mode="think", thinking=True)
        return self._finish(state, _sum(probe, self._think(messages, call_next, kw, info)), info)


class ThinkMemGate(ThinkingMechanism):
    name = "think_mem_gate"

    def __init__(self, execute_check=True, budget=None, budget_mode="auto", **kw):
        super().__init__(**kw)
        self.execute_check = execute_check
        self.budgeter = ThinkBudget(budget, budget_mode) if budget else None

    def covered(self, draft_text, messages, state):
        """(covered, reason) for a thinking-off draft turn."""
        p = parse_action(draft_text.strip())
        if p is None:
            return False, "format"
        _, action, arg = p
        if action in ("list_tables", "describe_table"):
            return True, "explore"
        if action == "submit":
            last = state.get("last_ok_sql")
            if last and state.get("last_ok_rows") and sqlutil.norm_sql(arg) == sqlutil.norm_sql(last):
                return True, "resubmit_seen_rows"
            return False, "submit_new"
        if action != "run_sql":
            return False, "unknown_action"
        tables = [t.lower() for t in sqlutil.tables_in(arg)]
        if not tables:
            return False, "no_tables"
        known = _known_tables(messages, state)
        missing = [t for t in tables if t not in known]
        if missing:
            return False, "tables_not_in_memory"
        if self.execute_check:
            db = state.get("backend")
            if db is not None:
                r = db.execute(arg, max_rows=1, timeout_s=10)
                if r.error:
                    return False, "query_error"
        return True, "tables_in_memory_and_runs"

    def step(self, messages, call_next, task, state, kw):
        steps = state["steps"]
        last = steps[-1] if steps else None
        if last and (last["tool"]["error"] or last["action"] == "format_error"):
            info = {"mode": "think_after_error", "thinking": True}
            return self._finish(state, self._think(messages, call_next, kw, info), info)
        draft = self._call(call_next, messages, kw, False)
        ok, why = self.covered(draft.text, messages, state)
        info = {"gate": why, "draft_tokens": draft.completion_tokens}
        if ok:
            info.update(mode="draft_kept", thinking=False)
            return self._finish(state, draft, info)
        info.update(mode="think", thinking=True, draft_wasted_tokens=draft.completion_tokens)
        return self._finish(state, _sum(draft, self._think(messages, call_next, kw, info)), info)

    def _think(self, messages, call_next, kw, info):
        if self.budgeter:
            return self.budgeter.budgeted_call(messages, call_next, kw, info)
        return self._call(call_next, messages, kw, True)


NAMES = ("think_off", "think_on", "think_budget", "ugt_think", "ugt_think_probe", "think_mem_gate")


def build(name, args):
    """Mechanism for a name in NAMES; knobs from run_agent.py args (getattr defaults so the
    module works before the new flags are added)."""
    g = lambda k, d: getattr(args, k, d)  # noqa: E731
    keep = g("think_keep_reasoning_chars", 4000)
    budget = g("think_budget", 512)
    bmode = g("think_budget_mode", "auto")
    if name in ("think_on", "think_off"):
        return ThinkFixed(name == "think_on", keep_reasoning_chars=keep)
    if name == "think_budget":
        return ThinkBudget(budget, bmode, keep_reasoning_chars=keep)
    if name in ("ugt_think", "ugt_think_probe"):
        return UGTThink(tau_run=g("ugt_tau_run", 0.95), tau_explore=g("ugt_tau_explore", 0.8),
                        tau_submit=g("ugt_tau_submit", 0.9), commit=not g("think_ugt_no_commit", False),
                        probe_only=(name == "ugt_think_probe"),
                        budget=budget if g("think_gate_budget", False) else None, budget_mode=bmode,
                        keep_reasoning_chars=keep)
    if name == "think_mem_gate":
        return ThinkMemGate(execute_check=not g("think_gate_no_execute", False),
                            budget=budget if g("think_gate_budget", False) else None, budget_mode=bmode,
                            keep_reasoning_chars=keep)
    raise ValueError(f"unknown thinking mechanism {name}")
