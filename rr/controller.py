"""Cost-aware per-step controller (mechanism 'controller'): a query optimizer over reasoning.

After every step the controller picks the plan for the next step by maximizing

    Q(x, a) = P(correct | x, a) - lam * E[cost | x, a] - mu * E[staleness risk | x, a]

over the arms below, where x is the online context (rr.learned_stop.step_features plus
warehouse-size and run-style features, `ctx_features`) and

    cost = C_LLM + C_SQL + C_verification   (+ C_maintenance, a per-question constant)
    C_LLM = predicted remaining decode tokens x ms/token x $/LLM-second
    C_SQL = predicted remaining warehouse $ at data scale S (BigQuery on-demand model of
            scripts/analysis/warehouse/model.py: billed logical bytes x S x $/TiB with a
            10 MiB-per-table minimum; interpolated between the 1x and 1000x heads)

Learned arms (trained offline by scripts/train_controller.py on the DESIGN split):
  stop          end the question with the fallback (last run_sql without error). Realized as
                COMMIT (a synthesized 'submit' of that query, no LLM tokens; the warehouse result
                cache makes the re-execution free) when the last step is that query and it
                returned rows, else as STOP (state['stop'], as learned_stop / loop_stop do).
  explore_think next step is metadata (describe_table / list_tables) with a Thought: a one-turn
                note asks the model to prefer describe_table over exploratory SQL.
  explore_fast  the same note, and the turn is pre-filled 'Action:' (no Thought).
  sql_think     a normal turn (the model chooses; usually run_sql). This is the baseline plan.
  sql_fast      the turn is pre-filled 'Action:' (act without a Thought).

Modifiers with cost-benefit gates whose benefit is a prior, NOT learned (the logged runs
contain no such actions, so there is no offline support; see docs/design/controller.md):
  retrieve      after an unknown-table/column error, the memory/schema lines (from the prompt)
                for the tables the failing query touches are appended to the observation.
                Cost: the added prompt tokens. Gate: retrieve_gain > lam * cost.
  verify        before a COMMIT whose query joins tables, check each join key for many-to-many
                fan-out with one COUNT/COUNT(DISTINCT) probe per side (billed bytes of the two
                columns x S). Gate: verify_gain * (1 - P(fallback correct)) > lam * C_verify.
                A many-to-many join cancels the commit; the step is generated with a Thought
                and a one-line note about the fan-out.

Staleness risk (mu): acting on memory without re-reading the database (stop, *_fast) carries
`stale_rate` when the prompt holds memory schema lines; 0 by default (static databases).

Every step records step['controller_info'] = {arm, realized, q, p, c_llm, c_sql, ...}.
The model is a plain JSON file (no sklearn at run time).
"""
import json
import math
import os
import re
import threading

from . import sqlutil
from .learned_stop import FEATURES as STOP_FEATURES, step_features
from .llm import LLMResponse
from .mechanisms import Mechanism

CONT_ARMS = ["explore_think", "explore_fast", "sql_think", "sql_fast"]
ARMS = ["stop"] + CONT_ARMS
EXTRA_FEATURES = ["log_ctx0", "log_db_mb", "log_last_sql_mb", "log_fb_mb", "log_mean_sql_mb",
                  "frac_thought", "last_thought", "last_err_unknown"]
FEATURES = STOP_FEATURES + EXTRA_FEATURES
MIB = 2 ** 20
TIB = 2 ** 40
_UNKNOWN = re.compile(r"not found|does not exist|no such (?:column|table)|does not have a column", re.I)
_SCHEMA_LINE = re.compile(r'^(?:-\s+)?("(?:[^"]|"")+"|[A-Za-z_][\w$]*)\((.*)$', re.M)
EXPLORE_NOTE = ("\n\n(Note: queries on this warehouse are billed by bytes scanned. Before running "
                "exploratory SQL, prefer describe_table to check columns and example values.)")


# ------------------------------------------------------------------ warehouse bytes (online)
class CatalogBytes:
    """Billed logical bytes of the columns a query references, from a catalog JSON written by
    scripts/analysis/warehouse/catalog.py. Regex binding (sqlrefs._regex_refs), so the same
    function runs offline and online without sqlglot. Unknown database -> 0 bytes."""

    def __init__(self, catalog_dir=None):
        self.dir = catalog_dir
        self.cats = {}
        self.memo = {}
        self.lock = threading.Lock()

    def catalog(self, db):
        if db not in self.cats:
            raw = None
            p = os.path.join(self.dir, f"catalog_{db}.json") if self.dir and db else None
            if p and os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    raw = json.load(f)
            cols = {}
            for t, info in (raw or {}).items():
                cols[t.lower()] = {c.lower(): int(ci.get("bytes") or 0) for c, ci in info["columns"].items()}
            pats = {t: re.compile(r'(?<![\w])"?' + re.escape(t) + r'"?(?![\w])') for t in cols}
            with self.lock:
                self.cats[db] = (cols, pats)
        return self.cats[db]

    def db_bytes(self, db):
        cols, _ = self.catalog(db)
        return sum(sum(c.values()) for c in cols.values())

    def refs(self, db, sql):
        """-> (bytes, tables, {(table, col)})."""
        key = (db, sql)
        if key in self.memo:
            return self.memo[key]
        cols, pats = self.catalog(db)
        low = (sql or "").lower()
        tables = [t for t, p in pats.items() if p.search(low)]
        star = re.search(r"select\s+(distinct\s+)?\*", low) is not None
        used = set()
        for t in tables:
            for c in cols[t]:
                if star or re.search(r'(?<![\w])' + re.escape(c) + r'(?![\w])', low):
                    used.add((t, c))
        out = (sum(cols[t][c] for t, c in used), tables, used)
        with self.lock:
            if len(self.memo) > 50000:
                self.memo.clear()
            self.memo[key] = out
        return out

    def col_bytes(self, db, table, col):
        cols, _ = self.catalog(db)
        return cols.get((table or "").lower(), {}).get((col or "").lower(), 0)


def _mb(b):
    return math.log1p(max(0.0, float(b or 0)) / MIB)


def ctx_features(steps, db=None, cb=None):
    """Online context after the last step: learned_stop features + warehouse and style features."""
    f = step_features(steps)
    cb = cb or CatalogBytes(None)
    sqls = [s for s in steps if s.get("action") in ("run_sql", "submit") and (s.get("arg") or "").strip()]
    by = [cb.refs(db, s["arg"])[0] for s in sqls]
    fb = None
    for s in steps:
        if s.get("action") == "run_sql" and not (s.get("tool") or {}).get("error"):
            fb = s
    last = steps[-1]
    th = [bool((s.get("thought") or "").strip()) for s in steps]
    f.update({
        "log_ctx0": math.log1p((steps[0].get("llm") or {}).get("context_chars") or 0),
        "log_db_mb": _mb(cb.db_bytes(db)) if db else 0.0,
        "log_last_sql_mb": _mb(by[-1]) if by else 0.0,
        "log_fb_mb": _mb(cb.refs(db, fb["arg"])[0]) if fb else 0.0,
        "log_mean_sql_mb": _mb(sum(by) / len(by)) if by else 0.0,
        "frac_thought": sum(th) / len(th),
        "last_thought": float(th[-1]),
        "last_err_unknown": float(bool((last.get("tool") or {}).get("error"))
                                  and bool(_UNKNOWN.search(last.get("obs") or ""))),
    })
    return f


def arm_of_step(step):
    """Logged arm of a step (the plan the logging policy took), given the fallback before it."""
    a = step.get("action")
    fast = not (step.get("thought") or "").strip()
    if a in ("list_tables", "describe_table"):
        return "explore_fast" if fast else "explore_think"
    return "sql_fast" if fast else "sql_think"  # run_sql, a new submit, format errors


# ------------------------------------------------------------------ model
def _sigmoid(z):
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


class ControllerModel:
    """JSON model: standardization; logistic heads
      fb        P(fallback correct)                                    (stop arm)
      up_<arm>  P(final right, fallback wrong | take arm next, then the logging policy)
      down      P(final wrong, fallback right | continue)              (shared: rare label)
    so P(correct | arm) = fb + up_<arm> - down (the gain is modeled directly, as in
    learned_stop: two separately estimated absolute probabilities make a noisy comparison);
    Poisson heads tok_<arm> (remaining decode tokens), wh1_<arm> / wh1000_<arm> (remaining
    warehouse $ at 1x / 1000x); cost constants."""

    def __init__(self, spec):
        self.spec = spec
        self.features = spec["features"]
        self.mean, self.scale = spec["mean"], spec["scale"]
        self.cost = spec["cost_params"]

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def x(self, feats):
        c = float(self.spec.get("clip", 1e9))
        return [max(-c, min(c, (float(feats.get(n, 0.0)) - m) / s))
                for n, m, s in zip(self.features, self.mean, self.scale)]

    def _lin(self, head, x):
        return head["intercept"] + sum(c * v for c, v in zip(head["coef"], x))

    def prob(self, name, x):
        h = self.spec["heads"][name]
        a, b = h.get("calib", [1.0, 0.0])
        return _sigmoid(a * self._lin(h, x) + b)

    def count(self, name, x):
        h = self.spec["heads"][name]
        return math.exp(min(30.0, self._lin(h, x))) * h.get("y_unit", 1.0)

    def llm_usd(self, tokens):
        c = self.cost
        return tokens * c["ms_per_token"] / 1000.0 * c["usd_per_llm_s"]

    @staticmethod
    def wh_at(w1, w1000, scale):
        """Warehouse $ at data scale S from the 1x and 1000x predictions: the 10 MiB minimum
        dominates at small S, scanned bytes (linear in S) at large S."""
        return max(w1, w1000 * scale / 1000.0)

    def _cont(self, x, suffix, scale, fb, down):
        tok = self.count(f"tok{suffix}", x)
        w = self.wh_at(self.count(f"wh1{suffix}", x), self.count(f"wh1000{suffix}", x), scale)
        g = self.prob(f"up{suffix}", x) - down
        return {"p": min(1.0, max(0.0, fb + g)), "gain": g, "tok": tok, "c_llm": self.llm_usd(tok), "c_sql": w}

    def arm_table(self, feats, scale):
        """'stop', 'continue' (pooled: continue under the logging policy) and each plan arm."""
        x = self.x(feats)
        fb = self.prob("fb", x) if feats.get("has_fallback") else 0.0
        down = self.prob("down", x) if feats.get("has_fallback") else 0.0
        out = {"stop": {"p": fb, "gain": 0.0, "tok": 0.0, "c_llm": 0.0, "c_sql": 0.0},
               "continue": self._cont(x, "", scale, fb, down)}
        for a in CONT_ARMS:
            out[a] = self._cont(x, f"_{a}", scale, fb, down)
        return out

    def decide(self, feats, lam, scale, mu=0.0, stale_rate=0.0, uses_memory=False,
               min_steps=1, allowed=None):
        """Two stages -> (arm, table with q per entry).
        1. stop vs continue: Q(stop) = P(fallback) - mu*risk against the pooled continuation
           value (the same rule as learned_stop, with the two-sided $ cost). Pooled because the
           max over four noisy per-arm values is biased upward (winner's curse) and would
           almost never stop.
        2. otherwise the plan arm with the largest per-arm Q."""
        tab = self.arm_table(feats, scale)
        risk_on = stale_rate if uses_memory else 0.0
        for a, r in tab.items():
            r["risk"] = risk_on if a in ("stop", "explore_fast", "sql_fast") else 0.0
            r["q"] = r["p"] - lam * (r["c_llm"] + r["c_sql"]) - mu * r["risk"]
        can_stop = (allowed is None or "stop" in allowed) and bool(feats.get("has_fallback")) \
            and feats.get("t", 0) >= min_steps
        if can_stop and tab["stop"]["q"] >= tab["continue"]["q"]:
            return "stop", tab
        cand = [a for a in CONT_ARMS if allowed is None or a in allowed] or ["sql_think"]
        return max(cand, key=lambda a: tab[a]["q"]), tab


# ------------------------------------------------------------------ mechanism
class Controller(Mechanism):
    name = "controller"

    def __init__(self, model_path, lam=None, mu=0.0, scale=1.0, stale_rate=0.0, catalog_dir=None,
                 arms=None, retrieve=True, verify=True, retrieve_gain=0.02, verify_gain=0.10,
                 maintenance_usd=0.0, min_steps=1):
        self.model = ControllerModel.load(model_path)
        rec = self.model.spec.get("lam_recommended", {})
        if lam is None:  # the design-split recommendation at the nearest trained scale
            ks = sorted(rec, key=lambda k: abs(math.log(float(k)) - math.log(max(scale, 1e-9))))
            lam = rec[ks[0]] if ks else 100.0
        self.lam, self.mu, self.scale = float(lam), float(mu), float(scale)
        self.stale_rate = float(stale_rate)
        self.cb = CatalogBytes(catalog_dir)
        self.allowed = set(arms) if arms else None
        self.retrieve, self.verify = retrieve, verify
        self.retrieve_gain, self.verify_gain = float(retrieve_gain), float(verify_gain)
        self.maintenance_usd = float(maintenance_usd)
        self.min_steps = min_steps
        c = self.model.cost
        self.bq_usd_per_tib, self.min_bytes = c.get("bq_usd_per_tib", 6.25), c.get("bq_min_mib", 10.0) * MIB

    # -- helpers
    def _bq_usd(self, nbytes, n_tables):
        return max(nbytes * self.scale, self.min_bytes * n_tables) / TIB * self.bq_usd_per_tib

    def transform_messages(self, messages, task, state):
        if "ctl_memory_text" not in state:  # memory/schema lines the prompt holds at the start
            txt = messages[0]["content"] + "\n" + (messages[1]["content"] if len(messages) > 1 else "")
            lines = {}
            for m in _SCHEMA_LINE.finditer(txt):
                lines.setdefault(sqlutil.unquote(m.group(1)).lower(), []).append(m.group(0)[:400])
            state["ctl_memory_text"] = lines
        plan = state.get("ctl_plan") or {}
        add = ""
        if plan.get("arm", "").startswith("explore"):
            add += EXPLORE_NOTE
        if plan.get("retrieve_text"):
            add += "\n\nRelevant notes:\n" + plan["retrieve_text"]
        if plan.get("verify_note"):
            add += "\n\n" + plan["verify_note"]
        if not add or messages[-1]["role"] != "user":
            return messages
        return messages[:-1] + [{"role": "user", "content": messages[-1]["content"] + add}]

    def prefill(self, task, state):
        plan = state.get("ctl_plan") or {}
        if plan.get("realized") == "prefill_action":
            return "Action:"
        return None

    def wrap_llm(self, messages, call_next, task, state, **kw):
        plan = state.get("ctl_plan") or {}
        if plan.get("realized") == "commit" and plan.get("sql"):
            plan["done"] = True
            return LLMResponse("Action: submit\nAction Input: " + plan["sql"], 0, 0, 0, 0.0, "stop")
        return call_next(messages, **kw)

    def _retrieve(self, step, state):
        if not step["tool"].get("error") or step.get("action") not in ("run_sql", "submit"):
            return None
        if not _UNKNOWN.search(step.get("obs") or ""):
            return None
        mem = state.get("ctl_memory_text") or {}
        lines = []
        for t in sqlutil.tables_in(step.get("arg") or ""):
            lines += mem.get(t.lower(), [])
        return "\n".join(dict.fromkeys(lines))[:2000] or None

    def _verify(self, task, sql, state, p_fb):
        """-> (cancel?, info). One COUNT/COUNT(DISTINCT) probe per side of every join key."""
        db = task.get("db_id")
        conds = sqlutil.join_conditions(sql or "")
        if not conds:
            return False, None
        cols = []
        for cond in conds:
            left, _, right = cond.partition(" = ")
            cols.append([tuple(left.rsplit(".", 1)), tuple(right.rsplit(".", 1))])
        nbytes = sum(self.cb.col_bytes(db, t, c) for pair in cols for t, c in pair)
        c_ver = sum(self._bq_usd(self.cb.col_bytes(db, t, c), 1) for pair in cols for t, c in pair)
        info = {"conds": conds, "bytes": nbytes, "c_verify": c_ver}
        if not self.verify_gain * (1.0 - p_fb) > self.lam * c_ver:
            info["skipped"] = "not worth its cost"
            return False, info
        be = state.get("backend")
        fan = []
        for cond, pair in zip(conds, cols):
            nonunique = 0
            for t, c in pair:
                r = be.execute(f'SELECT COUNT({_q(c)}) - COUNT(DISTINCT {_q(c)}) FROM {_q(t)}', max_rows=1,
                               timeout_s=10) if be is not None else None
                if r is not None and not r.error and r.rows and (r.rows[0][0] or 0) > 0:
                    nonunique += 1
            if nonunique == 2:
                fan.append(cond)
        info["many_to_many"] = fan
        return bool(fan), info

    def observe_step(self, task, step, state):
        plan = state.get("ctl_plan")
        if plan is not None:
            step.setdefault("controller_info", {})["applied"] = plan.get("realized")
        if step.get("action") == "submit" and not step["tool"]["error"]:
            state["ctl_plan"] = None
            return
        steps = state["steps"]
        feats = ctx_features(steps, task.get("db_id"), self.cb)
        uses_mem = bool(state.get("ctl_memory_text"))
        arm, tab = self.model.decide(feats, self.lam, self.scale, self.mu, self.stale_rate, uses_mem,
                                     self.min_steps, self.allowed)
        info = {"arm": arm, "lam": self.lam, "scale": self.scale,
                "q": {a: round(r["q"], 5) for a, r in tab.items()},
                "p": {a: round(r["p"], 4) for a, r in tab.items()},
                "tok": {a: round(r["tok"], 1) for a, r in tab.items()},
                "c_llm": {a: float(f"{r['c_llm']:.3g}") for a, r in tab.items()},
                "c_sql": {a: float(f"{r['c_sql']:.3g}") for a, r in tab.items()},
                "c_maintenance": self.maintenance_usd}
        new = {"arm": arm}
        if arm == "stop":
            fb = None
            for s in steps:
                if s.get("action") == "run_sql" and not s["tool"]["error"]:
                    fb = s
            commit = fb is steps[-1] and (fb["tool"].get("n_rows") or 0) > 0
            cancel = False
            if commit and self.verify:
                cancel, vinfo = self._verify(task, fb["arg"], state, tab["stop"]["p"])
                if vinfo:
                    info["verify"] = vinfo
            if cancel:
                new = {"arm": "sql_think", "realized": "think",
                       "verify_note": ("Verification: the join " + "; ".join(info["verify"]["many_to_many"])
                                       + " is many-to-many, so the result may count rows more than once.")}
            elif commit:
                new["realized"], new["sql"] = "commit", fb["arg"]
            else:
                new["realized"] = "stop"
                if not state.get("stop"):
                    state["stop"] = f"controller: stop (q_stop={tab['stop']['q']:.4f})"
        elif arm in ("explore_fast", "sql_fast"):
            new["realized"] = "prefill_action"
        else:
            new["realized"] = "think"
        if self.retrieve and new.get("realized") != "stop":
            txt = self._retrieve(step, state)
            if txt:
                c_ret = self.model.llm_usd(0) + len(txt) / 4 * self.model.cost.get("usd_per_prompt_token", 0.0)
                if self.retrieve_gain > self.lam * c_ret:
                    new["retrieve_text"] = txt
                    info["retrieve_chars"] = len(txt)
        info["realized"] = new.get("realized")
        step.setdefault("controller_info", {}).update(info)
        state["ctl_plan"] = new


def _q(name):
    return '"' + str(name).replace('"', '""') + '"'


def build(args):
    """From run_agent args (getattr defaults, so it works before the flags are registered)."""
    g = lambda k, d: getattr(args, k, d)  # noqa: E731
    arms = g("controller_arms", None)
    return Controller(g("controller_model", "results/analysis/controller/model.json"),
                      lam=g("controller_lambda", None), mu=g("controller_mu", 0.0),
                      scale=g("controller_scale", 1.0), stale_rate=g("controller_stale_rate", 0.0),
                      catalog_dir=g("controller_catalog_dir", "results/analysis/warehouse/cache"),
                      arms=arms.split(",") if arms else None,
                      retrieve=not g("controller_no_retrieve", False), verify=not g("controller_no_verify", False),
                      maintenance_usd=g("controller_maintenance_usd", 0.0))
