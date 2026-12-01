"""Learned stopping policy (mechanism 'learned_stop').

After every step the policy decides whether to end the question, framed as a
one-step optimal-stopping choice between
  stop now      -> the agent falls back to its last run_sql that ran without error
                   (exactly what Agent.run does after state['stop'])
  continue      -> the agent runs to its own end (submit, loop_stop, step limit).
Two calibrated logistic models estimate, from features available online at step t,
  p_up   = P(continuing turns a wrong stop-now answer into a right final answer)
  p_down = P(continuing turns a right stop-now answer into a wrong final answer)
and a Poisson (log-link) model estimates the expected remaining LLM seconds.
The policy stops when
  value * (p_up - p_down) < expected remaining LLM seconds,
where `value` is the number of LLM seconds one correct answer is worth (sweeping
it traces the cost/accuracy Pareto curve). Trained by scripts/train_stop_policy.py
on the design split only; the model is a plain JSON file (no sklearn at run time).
"""
import difflib
import json
import math
import re

from .mechanisms import Mechanism

FEATURES = [
    "t", "n_list", "n_describe", "n_run", "n_submit_err", "n_format_err",
    "n_errors", "err_streak", "frac_errors",
    "last_list", "last_describe", "last_run", "last_submit", "last_format", "last_error",
    "last_repeat", "max_repeat", "n_distinct_sql",
    "has_fallback", "fallback_nonempty", "fallback_log_rows", "steps_since_fallback",
    "last_ok_nonempty", "last_log_rows", "last_truncated", "sql_sim_last2", "fallback_is_last_sql",
    "log_cum_ctoks", "log_mean_ctoks", "cum_latency", "mean_latency",
    "log_thought_len", "log_mean_thought_len", "finish_length",
    "has_ugt", "ugt_p_last", "ugt_p_min", "ugt_thought_last",
    "has_gate", "gate_p_submit",
    "fb_distinct", "fb_limit", "fb_agg", "fb_join", "fb_where", "fb_log_len", "fb_one_row",
    "n_ok_sql", "describes_since_fallback",
]

_AGG = re.compile(r"\b(?:count|sum|avg|min|max)\s*\(", re.I)


def _key(step):
    return step.get("action"), " ".join((step.get("arg") or "").split())


def _log1p(x):
    return math.log1p(max(0.0, float(x or 0)))


def step_features(steps):
    """Features after the last step in `steps` (dicts as Agent.run records them).
    Uses only what the agent has seen so far, so it is the same online and offline."""
    t = len(steps)
    last = steps[-1]
    acts = [s.get("action") for s in steps]
    errs = [bool((s.get("tool") or {}).get("error")) for s in steps]
    streak = 0
    for e in reversed(errs):
        if not e:
            break
        streak += 1
    counts = {}
    for s in steps:
        if s.get("action") != "format_error":
            counts[_key(s)] = counts.get(_key(s), 0) + 1
    sqls = [s.get("arg") or "" for s in steps if s.get("action") in ("run_sql", "submit")]
    fb_i, fb = None, None
    for i, s in enumerate(steps):
        if s.get("action") == "run_sql" and not (s.get("tool") or {}).get("error"):
            fb_i, fb = i, s
    lt = last.get("tool") or {}
    ctoks = [(s.get("llm") or {}).get("completion_tokens") or 0 for s in steps]
    lats = [(s.get("llm") or {}).get("latency_s") or 0.0 for s in steps]
    tl = [len(s.get("thought") or "") for s in steps]
    ugts = [s["ugt_info"].get("p") for s in steps if isinstance(s.get("ugt_info"), dict)
            and s["ugt_info"].get("p") is not None]
    gates = [s["gate_info"].get("p_submit") for s in steps if isinstance(s.get("gate_info"), dict)
             and s["gate_info"].get("p_submit") is not None]
    lu = last.get("ugt_info") if isinstance(last.get("ugt_info"), dict) else {}
    is_sql = last.get("action") in ("run_sql", "submit")
    f = {
        "t": t,
        "n_list": acts.count("list_tables"), "n_describe": acts.count("describe_table"),
        "n_run": acts.count("run_sql"),
        "n_submit_err": sum(1 for a, e in zip(acts, errs) if a == "submit" and e),
        "n_format_err": acts.count("format_error"),
        "n_errors": sum(errs), "err_streak": streak, "frac_errors": sum(errs) / t,
        "last_list": float(last.get("action") == "list_tables"),
        "last_describe": float(last.get("action") == "describe_table"),
        "last_run": float(last.get("action") == "run_sql"),
        "last_submit": float(last.get("action") == "submit"),
        "last_format": float(last.get("action") == "format_error"),
        "last_error": float(errs[-1]),
        "last_repeat": counts.get(_key(last), 0), "max_repeat": max(counts.values(), default=0),
        "n_distinct_sql": len({" ".join(q.split()) for q in sqls}),
        "has_fallback": float(fb is not None),
        "fallback_nonempty": float(fb is not None and (fb["tool"].get("n_rows") or 0) > 0),
        "fallback_log_rows": _log1p(fb["tool"].get("n_rows")) if fb else 0.0,
        "steps_since_fallback": (t - 1 - fb_i) if fb else t,
        "last_ok_nonempty": float(is_sql and not errs[-1] and (lt.get("n_rows") or 0) > 0),
        "last_log_rows": _log1p(lt.get("n_rows")) if is_sql and not errs[-1] else 0.0,
        "last_truncated": float(bool(lt.get("truncated"))),
        "sql_sim_last2": difflib.SequenceMatcher(None, sqls[-2], sqls[-1]).ratio() if len(sqls) >= 2 else 0.0,
        "fallback_is_last_sql": float(fb is not None and bool(sqls) and fb.get("arg") == sqls[-1]),
        "log_cum_ctoks": _log1p(sum(ctoks)), "log_mean_ctoks": _log1p(sum(ctoks) / t),
        "cum_latency": sum(lats), "mean_latency": sum(lats) / t,
        "log_thought_len": _log1p(tl[-1]), "log_mean_thought_len": _log1p(sum(tl) / t),
        "finish_length": float((last.get("llm") or {}).get("finish_reason") == "length"),
        "has_ugt": float(bool(ugts)),
        "ugt_p_last": float(lu.get("p")) if lu.get("p") is not None else 1.0,
        "ugt_p_min": float(min(ugts)) if ugts else 1.0,
        "ugt_thought_last": float(bool(lu) and lu.get("mode") not in (None, "no_thought")),
        "has_gate": float(bool(gates)),
        "gate_p_submit": float(gates[-1]) if gates else 0.0,
    }
    # shape of the fallback query: a value probe (DISTINCT/LIMIT) is rarely the answer
    q = (fb.get("arg") or "") if fb else ""
    u = q.upper()
    f.update({
        "fb_distinct": float("DISTINCT" in u), "fb_limit": float(" LIMIT " in f" {u} "),
        "fb_agg": float(bool(_AGG.search(q))), "fb_join": float(" JOIN " in f" {u} "),
        "fb_where": float(" WHERE " in f" {u} "), "fb_log_len": _log1p(len(q)),
        "fb_one_row": float(fb is not None and fb["tool"].get("n_rows") == 1),
        "n_ok_sql": sum(1 for s in steps if s.get("action") == "run_sql" and not (s.get("tool") or {}).get("error")),
        "describes_since_fallback": sum(1 for s in steps[(fb_i + 1 if fb else 0):]
                                        if s.get("action") == "describe_table"),
    })
    return f


def _sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


class StopModel:
    """The JSON model: standardization, two calibrated logistic heads, a Poisson cost head."""

    def __init__(self, spec):
        self.spec = spec
        self.features = spec["features"]
        self.mean = spec["mean"]
        self.scale = spec["scale"]

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def _x(self, feats):
        c = float(self.spec.get("clip", 1e9))
        return [max(-c, min(c, (float(feats.get(n, 0.0)) - m) / s))
                for n, m, s in zip(self.features, self.mean, self.scale)]

    def _lin(self, head, x):
        return head["intercept"] + sum(c * v for c, v in zip(head["coef"], x))

    def _prob(self, head, x):
        z = self._lin(head, x)
        a, b = head.get("calib", [1.0, 0.0])
        return _sigmoid(a * z + b)

    def predict(self, feats):
        x = self._x(feats)
        cost = math.exp(min(20.0, self._lin(self.spec["cost"], x)))
        return {"p_up": self._prob(self.spec["up"], x), "p_down": self._prob(self.spec["down"], x),
                "cost_s": cost}

    def decide(self, feats, value, require_fallback=True, min_steps=1):
        """(stop?, prediction dict)."""
        pr = self.predict(feats)
        stop = value * (pr["p_up"] - pr["p_down"]) < pr["cost_s"]
        if require_fallback and not feats.get("has_fallback"):
            stop = False
        if feats.get("t", 0) < min_steps:
            stop = False
        return stop, pr


class LearnedStop(Mechanism):
    """Sets state['stop'] when value * expected accuracy gain of continuing is below the
    expected remaining LLM seconds. A successful submit at the same step still counts
    (Agent.run only honours stop for non-submit steps)."""
    name = "learned_stop"

    def __init__(self, model_path, value=None, require_fallback=None, min_steps=None):
        self.model = StopModel.load(model_path)
        spec = self.model.spec
        self.value = float(value if value is not None else spec.get("value", 100.0))
        self.require_fallback = spec.get("require_fallback", True) if require_fallback is None else require_fallback
        self.min_steps = int(spec.get("min_steps", 1) if min_steps is None else min_steps)

    def observe_step(self, task, step, state):
        if step.get("action") == "submit" and not step["tool"]["error"]:
            return  # the question ends anyway
        feats = step_features(state["steps"])
        stop, pr = self.model.decide(feats, self.value, self.require_fallback, self.min_steps)
        step["learned_stop_info"] = {k: round(v, 4) for k, v in pr.items()}
        if stop and not state.get("stop"):
            step["learned_stop_info"]["stop"] = True
            state["stop"] = (f"learned_stop: value*gain={self.value * (pr['p_up'] - pr['p_down']):.2f}"
                             f" < cost={pr['cost_s']:.2f}s")
