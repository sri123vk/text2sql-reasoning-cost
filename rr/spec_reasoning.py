"""spec_reasoning: speculative reuse of exploration *reasoning* at the level of semantic actions.

Idea 5 (docs/design/spec_reasoning.md). Earlier questions on a database leave behind the
exploration the agent did before a submit that returned rows: list_tables, describe_table,
value probes (SELECT DISTINCT c FROM t), table peeks and join probes. Those steps are stored
*abstracted* - (kind, identifiers) only: no literals, no WHERE/aggregate/draft query and never
the final SQL (the plan_cache lesson: borrowed SQL misled the agent). For a new question:

  1. retrieve   candidate plans of earlier questions on the same database by question-word
                overlap (+ overlap with the plan's tables), top-k;
  2. score      every candidate step by relevance to the new question: the table's or column's
                name words named in the question/hint, or the question naming a value seen in
                the probe's (verified) output; plus plan support;
  3. verify     each step against the DATABASE, cheaply and with no LLM tokens: describe and
                list_tables are deterministic (computed once per table and cached), a probe is
                run (it must return rows), a join must pass memory_v5's key-join check
                (one side unique, >= 90% containment) and run with rows;
  4. inject     up to `max_inject` accepted steps as already-executed (assistant turn,
                Observation) pairs right after the question, in the agent's own one-action
                turn format (the echo lesson: the model copies the format of what it sees, so
                injected turns look exactly like a normal turn: one Thought line, one Action,
                one Action Input; no compressed multi-action form). The model then continues
                from step k and only generates the uncertain remainder.

Overhead is explicit (state/record 'spec_reasoning'): DB milliseconds for verification, and
the extra prefill tokens (injected action text, now prefilled instead of decoded, plus the
expected observation tokens of steps the agent would not have taken), priced with the measured
latency model (~63 ms per output token, ~0.35 ms per uncached prompt token) against the decode
tokens the step cost when it was mined. A step whose expected overhead exceeds `max_overhead`
times its expected saving is not injected.

Safeguards (from the echo and plan_cache failures): no literals and no final/draft SQL in a
plan (abstraction + _literal_free check at write and at render time); at most `max_inject`
steps; a plan-similarity threshold; and in the 'spec_reasoning_rel' variant a per-step
relevance threshold `tau`. Plans are built from the agent's own trajectories only (never gold).

Not lossless: the conversation differs from what the model would have generated. Injected
steps do not count against the agent's step limit and are not passed to other mechanisms'
observe_step (memory does not learn from them).
"""
import json
import os
import re
import threading
import time

from . import sqlutil
from .mechanisms import Mechanism, _sql_name, _words
from .tools import ToolEnv

# measured latency model (results/analysis/REPORT.md section 1; docs/research/serving.md)
DECODE_S_PER_TOKEN = 0.063
PREFILL_S_PER_TOKEN = 0.00035
CHARS_PER_TOKEN = 3.5  # overridden by the offline calibration if given

KINDS = ("list_tables", "describe", "probe", "peek", "joinprobe")

# words that name nearly every table/column and so carry no relevance signal
_GENERIC = {"id", "name", "type", "code", "date", "number", "value", "the", "and", "what", "which",
            "how", "many", "with", "for", "are", "list", "all", "their", "that", "this", "from",
            "have", "has", "was", "were", "who", "whose", "among", "give", "state", "please",
            "average", "total", "count", "percentage", "highest", "lowest", "most", "least",
            "more", "than", "between", "each", "per", "does", "did", "refer", "refers"}

_STR_LIT = re.compile(r"'(?:[^']|'')*'")
_LIMIT_TAIL = re.compile(r"\s+limit\s+\d+\s*;?\s*$", re.I)
_DRAFT_KW = re.compile(r"\b(where|group\s+by|order\s+by|having|union|intersect|except|case|over)\b", re.I)
_AGG = re.compile(r"\b(count|sum|avg|min|max|cast|round|strftime|substr|iif)\s*\(", re.I)
_PEEK = re.compile(r"^\s*select\s+\*\s+from\s+(\S+)\s*$", re.I)


def _toks(chars):
    return chars / CHARS_PER_TOKEN


def _literal_free(text):
    """True if `text` (an abstract step argument) holds no SQL literal: no quoted string and
    no digit. Identifiers with digits (e.g. 'Assessment_2021') are rare; they are refused."""
    return not _STR_LIT.search(text) and not re.search(r"\d", text)


def abstract_step(action, arg, resolve=None):
    """Map one agent step to an abstract step (kind, arg) or None if it is not
    literal-free exploration. `resolve` maps a table name to its canonical name (or None)."""
    res = resolve or (lambda t: t)
    if action == "list_tables":
        return ("list_tables", "")
    if action == "describe_table":
        t = res((arg or "").strip())
        return ("describe", t) if t and _literal_free(t) else None
    if action != "run_sql":
        return None  # submit is never a plan step
    sql = " ".join((arg or "").split())
    pr = sqlutil.distinct_probe(sql)
    if pr:
        t, c = pr
        t = res(t)
        if t and _literal_free(t + c):
            return ("probe", f"{t}.{c}")
        return None
    body = _LIMIT_TAIL.sub("", sql)
    if _STR_LIT.search(body) or _DRAFT_KW.search(body) or _AGG.search(body) or "distinct" in body.lower():
        return None  # a draft or a filtered probe: carries literals or answer structure
    m = _PEEK.match(body)
    if m:
        t = res(sqlutil.unquote(m.group(1)))
        return ("peek", t) if t and _literal_free(t) else None
    if re.search(r"\bjoin\b", body, re.I) and re.match(r"^\s*select\s+\*\s+from\b", body, re.I):
        conds = sqlutil.join_conditions(body)
        if conds:
            out = []
            for c in conds:
                left, _, right = c.partition(" = ")
                ta, _, ca = left.rpartition(".")
                tb, _, cb = right.rpartition(".")
                ta, tb = res(ta), res(tb)
                if not (ta and tb):
                    return None
                out.append(" = ".join(sorted([f"{ta}.{ca}", f"{tb}.{cb}"], key=str.lower)))
            a = " AND ".join(sorted(set(out), key=str.lower))
            return ("joinprobe", a) if _literal_free(a) else None
    return None


def is_exploration(action, arg):
    """Exploration in the broad sense (the denominator of the offline estimate): list/describe,
    any value probe (also ones with literals), or a select-star join check."""
    if action in ("list_tables", "describe_table"):
        return True
    if action != "run_sql":
        return False
    return bool(sqlutil.is_value_probe(arg or "") or abstract_step("run_sql", arg))


def step_tables(step):
    kind, arg = step
    if kind in ("describe", "peek"):
        return [arg]
    if kind == "probe":
        return [arg.rpartition(".")[0]]
    if kind == "joinprobe":
        out = []
        for c in arg.split(" AND "):
            for side in c.split(" = "):
                t = side.rpartition(".")[0]
                if t not in out:
                    out.append(t)
        return out
    return []


def _join_sql(arg):
    conds = [c.split(" = ") for c in arg.split(" AND ")]
    tabs = step_tables(("joinprobe", arg))

    def col(side):
        t, _, c = side.rpartition(".")
        return f"{_sql_name(t)}.{_sql_name(c)}"

    sql = f"SELECT * FROM {_sql_name(tabs[0])}"
    joined = {tabs[0]}
    pending = list(conds)
    while pending:
        progressed = False
        for c in list(pending):
            ts = [s.rpartition(".")[0] for s in c]
            new = [t for t in ts if t not in joined]
            if len(new) <= 1 and any(t in joined for t in ts):
                if new:
                    sql += f" JOIN {_sql_name(new[0])} ON {col(c[0])} = {col(c[1])}"
                    joined.add(new[0])
                else:
                    sql += f" AND {col(c[0])} = {col(c[1])}"
                pending.remove(c)
                progressed = True
        if not progressed:
            return None  # disconnected join set
    return sql + " LIMIT 3"


def render_step(step, thoughts=True):
    """The assistant turn for an abstract step, in the agent's own one-action format,
    and (action, arg) for the tool. Returns None if the step cannot be rendered safely."""
    kind, arg = step
    if kind == "list_tables":
        th, action, inp = "I should see which tables exist.", "list_tables", "none"
    elif kind == "describe":
        th, action, inp = f"I need the columns of {arg}.", "describe_table", arg
    elif kind == "probe":
        t, _, c = arg.rpartition(".")
        th, action = f"Let me check how {c} values are written.", "run_sql"
        inp = f"SELECT DISTINCT {_sql_name(c)} FROM {_sql_name(t)} LIMIT 20"
    elif kind == "peek":
        th, action, inp = f"Let me look at a few rows of {arg}.", "run_sql", f"SELECT * FROM {_sql_name(arg)} LIMIT 5"
    elif kind == "joinprobe":
        inp = _join_sql(arg)
        if inp is None:
            return None
        th, action = "Let me check how these tables join.", "run_sql"
    else:
        return None
    # the rendered argument may hold LIMIT n and nothing else that is a literal
    if not _literal_free(_LIMIT_TAIL.sub("", inp)):
        return None
    text = (f"Thought: {th}\n" if thoughts else "") + f"Action: {action}\nAction Input: {inp}"
    return text, action, inp


def step_used(step, pred_sql):
    """Did the final SQL use what the step explored (its tables / column / joins)?"""
    if not pred_sql:
        return False
    kind, arg = step
    low = pred_sql.lower()
    tabs = {t.lower() for t in sqlutil.tables_in(pred_sql)}
    if kind == "list_tables":
        return True
    if kind in ("describe", "peek"):
        return arg.lower() in tabs
    if kind == "probe":
        t, _, c = arg.rpartition(".")
        return t.lower() in tabs and c.lower() in low
    if kind == "joinprobe":
        have = {j.lower() for j in sqlutil.join_conditions(pred_sql)}
        return all(c.lower() in have for c in arg.split(" AND "))
    return False


# ------------------------------------------------------------------------------------------
# relevance (shared with the offline estimate)
# ------------------------------------------------------------------------------------------
def question_words(task, use_evidence=True):
    s = task.get("question", "")
    if use_evidence and task.get("evidence"):
        s += " " + task["evidence"]
    return _words(s) - _GENERIC


def _name_words(name):
    return _words(name) - _GENERIC


def table_relevance(table, qw, columns_of):
    """1.0 if the question names the table, 0.6 if it names one of its columns, else 0."""
    if _name_words(table) & qw:
        return 1.0
    for c in columns_of(table) or []:
        if _name_words(c) & qw:
            return 0.6
    return 0.0


def step_relevance(step, qw, columns_of, probe_values=None):
    """Relevance of an abstract step to a question in [0, 1]. probe_values(step) -> set of
    words in the step's verified observation (value overlap), or None."""
    kind, arg = step
    if kind == "list_tables":
        return 1.0
    if kind in ("describe", "peek"):
        return table_relevance(arg, qw, columns_of)
    if kind == "probe":
        t, _, c = arg.rpartition(".")
        if _name_words(c) & qw:
            return 1.0
        vals = probe_values(step) if probe_values else None
        if vals and (vals - _GENERIC) & qw:
            return 1.0
        return 0.3 * table_relevance(t, qw, columns_of)
    if kind == "joinprobe":
        return min(table_relevance(t, qw, columns_of) for t in step_tables(step))
    return 0.0


def retrieve_plans(plans, qw, top_k=3, min_sim=0.1, columns_of=None):
    """Top-k earlier plans by Jaccard(question words) + 0.5 * share of the plan's tables the
    question names. Plans below min_sim are dropped."""
    scored = []
    for p in plans:
        pw = set(p["words"])
        j = len(qw & pw) / max(1, len(qw | pw))
        tabs = {t for s in p["steps"] for t in step_tables((s[0], s[1]))}
        if tabs and columns_of is not None:
            j += 0.5 * sum(1 for t in tabs if table_relevance(t, qw, columns_of) > 0) / len(tabs)
        if j >= min_sim:
            scored.append((j, p))
    scored.sort(key=lambda x: -x[0])
    return scored[:top_k]


def candidate_steps(retrieved):
    """Union of steps of the retrieved plans with support (share of plans) and the median
    decode tokens they cost when the plan was mined. Order: by kind, then first appearance."""
    agg = {}
    n = max(1, len(retrieved))
    for _, p in retrieved:
        seen = set()
        for kind, arg, used, tok in (tuple(s) + (0,) * (4 - len(s)) for s in p["steps"]):
            key = (kind, arg)
            if key in seen:
                continue
            seen.add(key)
            a = agg.setdefault(key, {"support": 0, "used": 0, "tokens": []})
            a["support"] += 1 / n
            a["used"] += int(bool(used))
            if tok:
                a["tokens"].append(tok)
    order = {k: i for i, k in enumerate(KINDS)}
    out = []
    for i, (key, a) in enumerate(agg.items()):
        toks = sorted(a["tokens"])
        a["tokens"] = toks[len(toks) // 2] if toks else 0
        out.append((order[key[0]], i, key, a))
    out.sort()
    return [(key, a) for _, _, key, a in out]


def select_steps(cands, qw, columns_of, probe_values=None, max_inject=4, tau=None, min_support=0.0):
    """Choose steps to inject: relevance >= tau (if given), support >= min_support, at most
    max_inject, list_tables first, then describes, probes, peeks and joins (a join only if all
    its tables are among the chosen describes)."""
    chosen = []
    for key, a in cands:
        if len(chosen) >= max_inject:
            break
        rel = step_relevance(key, qw, columns_of, probe_values)
        if tau is not None and rel < tau:
            continue
        if a["support"] < min_support:
            continue
        if key[0] == "joinprobe":
            described = {k[1] for k, _ in chosen if k[0] == "describe"}
            if not all(t in described for t in step_tables(key)):
                continue
        chosen.append((key, dict(a, relevance=rel)))
    return chosen


def known_from_prefix(text):
    """Abstract steps whose result a memory block already shows (db_memory / db_memory_v5
    rendering): '- Tables: ...' -> list_tables, '- t(col ...)' -> describe t,
    '- t.c values: ...' -> probe t.c. Injecting those would only duplicate the notes."""
    out = set()
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if ln.startswith("- Tables:"):
            out.add(("list_tables", ""))
            continue
        m = re.match(r'^- ((?:"[^"]+")|[^\s(]+)\.((?:"[^"]+")|[^\s(]+) values:', ln)
        if m:
            out.add(("probe", f"{sqlutil.unquote(m.group(1))}.{sqlutil.unquote(m.group(2))}".lower()))
            continue
        m = re.match(r'^- ((?:"[^"]+")|[^\s(]+)\(', ln)
        if m:
            out.add(("describe", sqlutil.unquote(m.group(1)).lower()))
    return out


def known_from_fact_ids(ids):
    """The same from a record's facts_injected ids ('tables', 'schema:t', 'values:t.c')."""
    out = set()
    for f in ids or []:
        if f == "tables":
            out.add(("list_tables", ""))
        elif f.startswith("schema:"):
            out.add(("describe", f[7:].lower()))
        elif f.startswith("values:"):
            out.add(("probe", f[7:].lower()))
    return out


# ------------------------------------------------------------------------------------------
# the mechanism
# ------------------------------------------------------------------------------------------
class SpecReasoning(Mechanism):
    name = "spec_reasoning"

    def __init__(self, store_dir, max_inject=4, tau=None, top_k=3, min_sim=0.1, min_support=0.0,
                 thoughts=True, max_rows=20, max_obs_chars=4000, max_overhead=0.25,
                 joins=True, use_evidence=True, skip_known=True):
        self.store_dir = store_dir
        self.skip_known = skip_known
        self.max_inject = max_inject
        self.tau = tau
        self.top_k = top_k
        self.min_sim = min_sim
        self.min_support = min_support
        self.thoughts = thoughts
        self.max_rows = max_rows
        self.max_obs_chars = max_obs_chars
        self.max_overhead = max_overhead
        self.joins = joins
        self.use_evidence = use_evidence
        if tau is not None:
            self.name = "spec_reasoning_rel"
        self._plans = {}
        self._obs_cache = {}   # (db_id, action, arg) -> (obs_text, error, n_rows, db_ms)
        self._join_cache = {}  # memory_v5 key-join check cache (cond -> bool)
        self._lock = threading.Lock()
        os.makedirs(store_dir, exist_ok=True)

    # -- store -------------------------------------------------------------------------
    def _get(self, db_id):
        with self._lock:
            if db_id not in self._plans:
                p = os.path.join(self.store_dir, f"{db_id}.json")
                self._plans[db_id] = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
            return self._plans[db_id]

    # -- verification (database only, no LLM) ------------------------------------------
    def _tool_obs(self, db_id, env, action, arg):
        key = (db_id, action, arg)
        with self._lock:
            hit = self._obs_cache.get(key)
        if hit is not None:
            return hit + (0.0,)  # cached: deterministic, no DB time spent now
        t0 = time.perf_counter()
        r = env.call(action, arg)
        ms = (time.perf_counter() - t0) * 1000
        text = r.text
        if len(text) > self.max_obs_chars:
            text = text[: self.max_obs_chars] + "\n... (observation truncated)"
        out = (text, r.error, r.n_rows or 0)
        with self._lock:
            self._obs_cache[key] = out
        return out + (ms,)

    def _key_join_ok(self, arg, db):
        from .memory_v5 import DBMemoryV5
        for c in arg.split(" AND "):
            # reuse the exact check of db_memory_v5 (one side unique, >= 90% containment)
            if not DBMemoryV5._key_join(self, c, db):
                return False
        return True

    def verify(self, db_id, step, env):
        """(ok, obs_text, db_ms). ok requires: the table(s) exist; the tool runs without error;
        a probe/peek/join returns rows; a join passes the key-join check."""
        db = env.db
        kind, arg = step
        r = render_step(step, self.thoughts)
        if r is None:
            return False, "", 0.0
        _, action, inp = r
        ms0 = time.perf_counter()
        for t in step_tables(step):
            if not db.resolve_table(t):
                return False, "", (time.perf_counter() - ms0) * 1000
        if kind == "joinprobe":
            if not self.joins or not self._key_join_ok(arg, db):
                return False, "", (time.perf_counter() - ms0) * 1000
        pre_ms = (time.perf_counter() - ms0) * 1000
        text, err, n_rows, ms = self._tool_obs(db_id, env, action, inp)
        if err or (action == "run_sql" and not n_rows):
            return False, text, pre_ms + ms
        return True, text, pre_ms + ms

    # -- choice (shared by the hook and the offline estimate) -----------------------------
    def choose(self, task, db_id, db, plans, known=None):
        """Retrieve, score, verify and price candidate steps for `task`. Returns (accepted, info);
        accepted is a list of dicts with the abstract step, the rendered turn and observation."""
        info = {"n_plans": len(plans), "candidates": 0, "injected": [], "rejected": [],
                "verify_db_ms": 0.0}
        if not plans:
            return [], info
        env = ToolEnv(db, max_rows=self.max_rows)
        qw = question_words(task, self.use_evidence)

        def columns_of(t):
            rt = db.resolve_table(t)
            return [c for c, _ in db.columns(rt)] if rt else []

        retrieved = retrieve_plans(plans, qw, self.top_k, self.min_sim, columns_of)
        cands = candidate_steps(retrieved)
        if known:  # already in the memory notes: injecting it would only duplicate them
            kept = [(k, a) for k, a in cands if (k[0], k[1].lower()) not in known]
            info["skipped_known"] = len(cands) - len(kept)
            cands = kept
        info["candidates"] = len(cands)
        info["retrieved"] = [{"qid": p["qid"], "sim": round(s, 3)} for s, p in retrieved]
        verified = {}

        def probe_values(step):
            ok, text, _ = self._verify_cached(db_id, step, env, verified, info)
            return _words(text) if ok else None

        chosen = select_steps(cands, qw, columns_of, probe_values, self.max_inject, self.tau,
                              self.min_support)
        accepted, total_prefill_tok, total_saved_tok = [], 0.0, 0.0
        for key, a in chosen:
            ok, text, ms = self._verify_cached(db_id, key, env, verified, info)
            if not ok:
                info["rejected"].append({"step": list(key), "why": "verify"})
                continue
            turn, _, _ = render_step(key, self.thoughts)
            obs = "Observation: " + text
            exp_saved_tok = a["tokens"] or 0
            # overhead: the turn's text is prefilled instead of decoded; if the agent would not
            # have taken the step (prob ~ 1 - relevance) its observation is extra prefill as well
            pre_tok = _toks(len(turn)) + (1 - a["relevance"]) * _toks(len(obs))
            over_s = ms / 1000 + pre_tok * PREFILL_S_PER_TOKEN
            save_s = a["relevance"] * exp_saved_tok * DECODE_S_PER_TOKEN
            if exp_saved_tok and over_s > self.max_overhead * save_s:
                info["rejected"].append({"step": list(key), "why": "overhead",
                                         "over_s": round(over_s, 4), "save_s": round(save_s, 4)})
                continue
            accepted.append({"step": key, "turn": turn, "obs": obs, "db_ms": ms,
                             "relevance": a["relevance"], "support": a["support"],
                             "exp_tokens": exp_saved_tok})
            total_prefill_tok += _toks(len(turn) + len(obs))
            total_saved_tok += exp_saved_tok
            info["injected"].append({"step": list(key), "relevance": round(a["relevance"], 2),
                                     "support": round(a["support"], 2), "exp_tokens": exp_saved_tok,
                                     "db_ms": round(ms, 2)})
        info["prefill_tokens_est"] = round(total_prefill_tok)
        info["exp_saved_decode_tokens"] = round(total_saved_tok)
        info["overhead_s_est"] = round(info["verify_db_ms"] / 1000 + total_prefill_tok * PREFILL_S_PER_TOKEN, 4)
        info["exp_saving_s"] = round(total_saved_tok * DECODE_S_PER_TOKEN, 4)
        return accepted, info

    # -- hooks ---------------------------------------------------------------------------
    def task_context(self, task, state):
        db_id = task["db_id"]
        # memory mechanisms listed before this one have set their block by now
        known = known_from_prefix(state.get("memory_prefix")) if self.skip_known else None
        accepted, info = self.choose(task, db_id, state["backend"], self._get(db_id), known)
        state["spec_info"] = info
        pairs = []
        for x in accepted:
            pairs.append({"role": "assistant", "content": x["turn"]})
            pairs.append({"role": "user", "content": x["obs"]})
        state["spec_pairs"] = pairs
        state["spec_steps"] = [x["step"] for x in accepted]
        return "", [f"spec:{k[0]}:{k[1]}" for k in state["spec_steps"]]

    def _verify_cached(self, db_id, step, env, verified, info):
        if step not in verified:
            verified[step] = self.verify(db_id, step, env)
            info["verify_db_ms"] = round(info["verify_db_ms"] + verified[step][2], 3)
        return verified[step]

    def transform_messages(self, messages, task, state):
        pairs = state.get("spec_pairs")
        if not pairs:
            return messages
        # right after the question, before anything the agent did: the same position every
        # step, so the prefix cache holds it after the first call
        return messages[:2] + pairs + messages[2:]

    def task_end(self, task, record, state):
        info = state.get("spec_info")
        if info is not None:
            record["spec_reasoning"] = info
        steps = record["steps"]
        last = steps[-1] if steps else None
        if not (last and last["action"] == "submit" and not last["tool"]["error"] and last["tool"]["n_rows"]):
            return
        db = state["backend"]
        pred = record.get("pred_sql") or ""
        plan, seen = [], set()
        tok_of = {tuple(x["step"]): x.get("exp_tokens", 0) for x in (info or {}).get("injected", [])}
        for key in state.get("spec_steps", []):
            if key not in seen:
                seen.add(key)
                plan.append([key[0], key[1], step_used(key, pred), tok_of.get(key, 0)])
        for s in steps:
            if s["action"] == "format_error" or s["tool"]["error"]:
                continue
            key = abstract_step(s["action"], s.get("arg", ""), db.resolve_table)
            if key is None or key in seen:
                continue
            if not _literal_free(key[1]):  # belt and braces: never store a literal
                continue
            seen.add(key)
            plan.append([key[0], key[1], step_used(key, pred), s["llm"].get("completion_tokens") or 0])
        if not plan:
            return
        plans = self._get(task["db_id"])
        with self._lock:
            plans.append({"qid": task["question_id"], "words": sorted(question_words(task, self.use_evidence)),
                          "steps": plan})
            with open(os.path.join(self.store_dir, f"{task['db_id']}.json"), "w", encoding="utf-8",
                      newline="\n") as f:
                json.dump(plans, f, indent=1)


def build(name, out_dir, args, names=""):
    """Registration helper: spec_reasoning (plan-similarity threshold + overhead guard) or
    spec_reasoning_rel (plus a per-step relevance threshold --spec-tau). Optional agent args
    (read with defaults, so run_agent.py needs no change to run the defaults):
    --spec-max-inject (4), --spec-tau (0.6), --spec-dup-memory (inject steps the memory notes
    already show; default off)."""
    no_thoughts = "no_thoughts" in [x.strip() for x in names.replace("+", ",").split(",")]
    return SpecReasoning(os.path.join(out_dir, "spec_plans"),
                         max_inject=getattr(args, "spec_max_inject", 4),
                         tau=(getattr(args, "spec_tau", 0.6) if name == "spec_reasoning_rel" else None),
                         thoughts=not no_thoughts, max_rows=getattr(args, "max_rows", 20),
                         skip_known=not getattr(args, "spec_dup_memory", False))
