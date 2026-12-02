"""Reuse mechanisms. Each is a set of hooks around the unmodified ReAct loop.

Scope 1 (within one question):
  mask_obs     - observation masking: older tool outputs are replaced by a stub
  error_hints  - DB errors are returned with did-you-mean suggestions
Scope 2 (across questions on the same database):
  db_memory    - facts learned from earlier questions' tool results are
                 written to a per-database store and injected into later prompts
  db_memory_prefix - the same store as a fixed system-prompt block, so the
                 prefix cache reuses it across questions (model-level reuse)
Also scope 1:
  dedup_actions - a repeated identical action returns its earlier result
Reference condition:
  schema_upfront - full schema in the prompt (no exploration needed); bounds
                   how much exploration reasoning there is to save

Prefix (KV) caching is a server setting (vLLM --enable-prefix-caching), not a
mechanism here; the harness records cached tokens per call.
"""
import difflib
import json
import os
import re
import threading

from . import sqlutil
from .db import qident
from .tools import ToolResult


class Mechanism:
    name = "base"

    def task_context(self, task, state):
        """Return (notes_text, list_of_fact_ids) appended to the first user message."""
        return "", []

    def transform_messages(self, messages, task, state):
        return messages

    def wrap_tool(self, action, arg, call_next, task, state) -> ToolResult:
        return call_next(action, arg)

    def observe_step(self, task, step, state):
        pass

    def task_end(self, task, record, state):
        pass

    def prefill(self, task, state):
        """Text the next assistant turn starts with (the model continues it), or None."""
        return None

    def wrap_llm(self, messages, call_next, task, state, **kw):
        return call_next(messages, **kw)

    def on_change(self, db_id, change, backend):
        """The harness changed the database between questions (evolving-database runs)."""
        pass


# --------------------------------------------------------------------------
# Scope 1
# --------------------------------------------------------------------------
class ObservationMasking(Mechanism):
    """Keep the last `keep_last` observations verbatim; replace older ones with
    a short stub once the context passes `trigger_chars`; an observation
    shorter than its stub is left as it is. A masked observation
    stays masked, so the prompt prefix only changes at masking events (this
    limits, but does not remove, the loss of prefix-cache hits)."""
    name = "mask_obs"

    def __init__(self, keep_last=2, trigger_chars=6000, head_chars=160):
        self.keep_last = keep_last
        self.trigger_chars = trigger_chars
        self.head_chars = head_chars

    def transform_messages(self, messages, task, state):
        total = sum(len(m["content"]) for m in messages)
        obs_idx = [i for i, m in enumerate(messages)
                   if m["role"] == "user" and m["content"].startswith("Observation:")]
        masked = state["masked"]
        if total > self.trigger_chars:
            for i in obs_idx[: max(0, len(obs_idx) - self.keep_last)]:
                # a stub longer than the observation would add tokens: leave short ones as they are
                if len(self._stub(messages[i]["content"])) < len(messages[i]["content"]):
                    masked.add(i)
        if not masked:
            return messages
        return [{"role": "user", "content": self._stub(m["content"])} if i in masked else m
                for i, m in enumerate(messages)]

    def _stub(self, c):
        return f"{c[: self.head_chars].rstrip()} ... [older observation masked, {len(c)} chars]"


class DedupActions(Mechanism):
    """An action repeated verbatim within a question (same tool, same argument up to
    whitespace and case) is not run again: the earlier result comes back with a
    note to change approach. Targets loops (baseline: 432 repeated tool calls in
    81 of 398 questions)."""
    name = "dedup_actions"

    def wrap_tool(self, action, arg, call_next, task, state):
        key = (action, " ".join(arg.split()))  # case kept: literals differ
        seen = state.setdefault("dedup_seen", {})
        if key in seen:
            first_step, prev = seen[key]
            return ToolResult(f"You already ran this exact action at step {first_step}; the result is "
                              f"the same:\n{prev.text}\nDo not repeat it: change the query or submit.",
                              error=prev.error, n_rows=prev.n_rows, truncated=prev.truncated,
                              served_by="dedup_actions")
        res = call_next(action, arg)
        seen[key] = (len(state["steps"]), res)
        return res


class LoopStop(Mechanism):
    """End a question that is looping: after `max_errors` tool errors in a row, or when
    the same action (tool + argument) is issued for the `max_repeats`+1-th time. The
    agent then falls back to its last query that ran without error. Thresholds chosen
    by replaying the baseline runs on the design split (errors>=4 or 3rd identical
    action: 15-21% of completion tokens saved, at most 2 of ~33 correct answers at risk)."""
    name = "loop_stop"

    def __init__(self, max_errors=4, max_repeats=2):
        self.max_errors = max_errors
        self.max_repeats = max_repeats

    def observe_step(self, task, step, state):
        run = state["loop_errors"] = state.get("loop_errors", 0) + 1 if step["tool"]["error"] else 0
        counts = state.setdefault("loop_counts", {})
        key = (step["action"], " ".join((step.get("arg") or "").split()))
        if step["action"] != "format_error":
            counts[key] = counts.get(key, 0) + 1
        if run >= self.max_errors:
            state["stop"] = f"{run} errors in a row"
        elif counts.get(key, 0) > self.max_repeats:
            state["stop"] = f"action repeated {counts[key]} times"


class ShortThoughts(Mechanism):
    """Ask for a one-sentence Thought. Decoding is ~95% of LLM time and thoughts are
    ~73% of the output, so this targets the largest cost directly."""
    name = "short_thoughts"
    NOTE = ("\n\nKeep each Thought to one short sentence (at most about 25 words). "
            "Do not restate the question, the schema or earlier results.")

    def transform_messages(self, messages, task, state):
        return [{"role": "system", "content": messages[0]["content"] + self.NOTE}] + messages[1:]


_UNKNOWN_PATTERNS = [
    re.compile(r'Referenced column "?([^"\s]+)"? not found', re.I),
    re.compile(r'does not have a column named "?([^"\s]+)"?', re.I),  # DuckDB, alias-qualified column
    re.compile(r'column "?([^"\s]+)"? (?:not found|does not exist)', re.I),
    re.compile(r"no such column:\s*([\w\.\"`]+)", re.I),
    re.compile(r'Table with name "?([^"\s]+)"? does not exist', re.I),
    re.compile(r"no such table:\s*([\w\.\"`]+)", re.I),
]


class ErrorHints(Mechanism):
    """When a query fails on an unknown table or column, append the closest
    real names and the columns of the tables the query touches. Saves the
    describe/retry steps an agent would otherwise spend recovering."""
    name = "error_hints"

    def wrap_tool(self, action, arg, call_next, task, state):
        res = call_next(action, arg)
        if not res.error or action not in ("run_sql", "submit"):
            return res
        db = state["backend"]
        bad, is_table = None, False
        for p in _UNKNOWN_PATTERNS:
            m = p.search(res.text)
            if m:
                bad = sqlutil.unquote(m.group(1).split(".")[-1])
                is_table = "table" in p.pattern.lower()
                break
        hints = []
        tables = db.tables()
        if bad is not None and is_table:
            cand = difflib.get_close_matches(bad, tables, n=3, cutoff=0.4)
            if cand:
                hints.append("Did you mean table: " + ", ".join(cand) + "?")
            hints.append("Tables: " + ", ".join(tables))
        elif bad is not None:
            all_cols = sorted({c for t in tables for c, _ in db.columns(t)})
            cand = difflib.get_close_matches(bad, all_cols, n=3, cutoff=0.5)
            cand += [c for c in all_cols if bad.lower() in c.lower() and c not in cand][:2]
            if cand:
                hints.append("Did you mean column: " + ", ".join(cand) + "?")
        touched = [db.resolve_table(t) for t in sqlutil.tables_in(arg)]
        for t in [t for t in touched if t][:3]:
            hints.append(f"Columns of {t}: " + ", ".join(c for c, _ in db.columns(t)))
        if hints:
            res.text = res.text + "\nHint: " + "\n".join(hints)
            res.served_by = "db+error_hints"
        return res


# --------------------------------------------------------------------------
# Scope 2
# --------------------------------------------------------------------------
def _reserved():
    try:
        import duckdb
        return {r[0].lower() for r in duckdb.sql(
            "SELECT keyword_name FROM duckdb_keywords() WHERE keyword_category <> 'unreserved'").fetchall()}
    except Exception:  # noqa: BLE001
        return set()


_RESERVED = _reserved()


def _sql_name(n: str) -> str:
    """Quote a name the agent must quote in SQL: spaces/symbols, or a reserved word
    (the financial table `order`)."""
    ok = re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", n) and n.lower() not in _RESERVED
    return n if ok else qident(n)


def _words(s: str) -> set[str]:
    toks = re.split(r"[^A-Za-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", s))
    out = set()
    for t in toks:
        t = t.lower()
        if len(t) < 3:
            continue
        out.add(t[:-1] if t.endswith("s") and len(t) > 3 else t)
    return out


class DBMemory(Mechanism):
    """Per-database fact store, written from the agent's own tool results
    (never from gold SQL), injected into later questions on the same database.

    Fact kinds: tables (table list), schema (table -> columns),
    values (distinct values of a column), join (a join condition that ran and
    returned rows), failure (an identifier that does not exist).

    mode='online': store grows as questions are answered (in question order).
    mode='frozen': load a store built elsewhere (e.g. on the design split)
    and never update it, for held-out evaluation.

    placement='question': facts matching the question's words go into the first
    user message (text reuse; the prefix differs per question from the question on).
    placement='prefix': all facts, in the order they were learned and cut at the
    budget, go at the end of the system message. Every question on the database
    then shares that block as a prompt prefix, so vLLM's prefix cache computes it
    once (model-level reuse across questions). Facts are only appended, so earlier
    facts keep their position and stay cached as the store grows.
    """
    name = "db_memory"

    def __init__(self, store_dir, budget_chars=1500, mode="online", load_dir=None,
                 kinds=("tables", "schema", "values", "join", "failure"), max_values=12,
                 placement="question"):
        self.placement = placement
        self.store_dir = store_dir
        self.budget_chars = budget_chars
        self.mode = mode
        self.load_dir = load_dir
        self.kinds = set(kinds)
        self.max_values = max_values
        self._stores = {}
        self._lock = threading.Lock()
        os.makedirs(store_dir, exist_ok=True)

    # -- storage --
    def _path(self, d, db_id):
        return os.path.join(d, f"{db_id}.json")

    def _store(self, db_id):
        with self._lock:
            if db_id not in self._stores:
                src = self._path(self.load_dir or self.store_dir, db_id)
                facts = {}
                if os.path.exists(src):
                    with open(src, encoding="utf-8") as f:
                        facts = json.load(f)
                self._stores[db_id] = facts
            return self._stores[db_id]

    def _save(self, db_id):
        if self.mode != "online":
            return
        with self._lock:
            with open(self._path(self.store_dir, db_id), "w", encoding="utf-8", newline="\n") as f:
                json.dump(self._stores[db_id], f, indent=1)

    def _put(self, store, fid, kind, text, keys, qid):
        if kind not in self.kinds:
            return
        if fid in store:
            store[fid]["hits_written"] = store[fid].get("hits_written", 1) + 1
            return
        store[fid] = {"kind": kind, "text": text, "keys": sorted(keys), "source_qid": qid,
                      "hits_written": 1}

    # -- hooks --
    def task_context(self, task, state):
        store = self._store(task["db_id"])
        if not store:
            return "", []
        if self.placement == "prefix":
            lines, used, chosen = [], 0, []
            for fid, f in store.items():  # insertion order: learned order
                t = "- " + f["text"]
                if used + len(t) > self.budget_chars:
                    break  # stop (not skip), so the block only ever grows at its end
                lines.append(t)
                used += len(t)
                chosen.append(fid)
            state["memory_prefix"] = ("\n\nNotes about this database from earlier questions (taken from "
                                      "previous query results; may be incomplete):\n" + "\n".join(lines))
            return "", chosen
        qwords = _words(task["question"] + " " + (task.get("evidence") or ""))
        order = {"tables": 0, "schema": 1, "join": 2, "values": 3, "failure": 4}
        scored = []
        for fid, f in store.items():
            overlap = len(qwords & set(f["keys"]))
            if f["kind"] == "tables":
                overlap = 10 ** 6  # always first
            elif overlap == 0:
                continue
            scored.append((-overlap, order[f["kind"]], fid))
        scored.sort()
        lines, used, chosen = [], 0, []
        for _, _, fid in scored:
            t = "- " + store[fid]["text"]
            room = self.budget_chars - used
            if len(t) > room:
                # a wide table's schema used to be skipped outright; give it what room is left
                if store[fid]["kind"] != "schema" or room < 300:
                    continue
                t = t[: room - 4] + " ..."
            lines.append(t)
            used += len(t)
            chosen.append(fid)
        if not lines:
            return "", []
        notes = ("Notes about this database from earlier questions (taken from previous query "
                 "results; may be incomplete):\n" + "\n".join(lines))
        return notes, chosen

    def transform_messages(self, messages, task, state):
        block = state.get("memory_prefix")
        if not block:
            return messages
        return [{"role": "system", "content": messages[0]["content"] + block}] + messages[1:]

    def observe_step(self, task, step, state):
        if self.mode != "online":
            return
        store = self._store(task["db_id"])
        qid = task["question_id"]
        a, arg, tool, obs = step["action"], step.get("arg", ""), step["tool"], step["obs"]
        db = state["backend"]
        if a == "list_tables" and not tool["error"]:
            self._put(store, "tables", "tables", obs.strip(), set(), qid)
        elif a == "describe_table" and not tool["error"]:
            t = db.resolve_table(arg)
            if t:
                cols = db.columns(t)
                # quote names the agent must quote in SQL (spaces, symbols), as it would have to
                text = f"{_sql_name(t)}(" + ", ".join(f"{_sql_name(c)} {ty}" for c, ty in cols) + ")"
                self._put(store, f"schema:{t}", "schema", text,
                          _words(t) | set().union(*[_words(c) for c, _ in cols]), qid)
        elif a in ("run_sql", "submit"):
            if tool["error"]:
                for p in _UNKNOWN_PATTERNS:
                    m = p.search(obs)
                    if m:
                        bad = sqlutil.unquote(m.group(1).split(".")[-1])
                        # An unknown-column error only means "not in the tables this query
                        # used". Store it only if no table in the database has that name, so
                        # the note is true (heldout: 44 of 75 old failure facts were false).
                        is_table = "table" in p.pattern.lower()
                        names = db.tables() if is_table else \
                            {c for t in db.tables() for c, _ in db.columns(t)}
                        if bad.lower() not in {n.lower() for n in names}:
                            what = "table" if is_table else "column"
                            self._put(store, f"failure:{bad.lower()}", "failure",
                                      f"no {what} named '{bad}' exists in this database",
                                      _words(bad), qid)
                        break
                return
            if not tool["n_rows"]:
                return
            probe = sqlutil.distinct_probe(arg)
            if probe:
                t, c = probe
                body = obs.splitlines()
                if body and body[0].startswith("Submitted"):
                    body = body[1:]  # submit preview: the header is the next line
                vals = [ln for ln in body[1:] if ln and not ln.startswith("(")
                        and not ln.startswith("...") and not ln.startswith("Submitted")]
                vals = vals[: self.max_values]
                more = " ..." if tool["truncated"] or len(vals) == self.max_values else ""
                self._put(store, f"values:{t}.{c}".lower(), "values",
                          f"{t}.{c} values: " + ", ".join(vals) + more,
                          _words(t) | _words(c) | set().union(*[_words(v) for v in vals] or [set()]), qid)
            for cond in sqlutil.join_conditions(arg):
                self._put(store, f"join:{cond.lower()}", "join", f"join {cond}",
                          _words(cond), qid)

    def task_end(self, task, record, state):
        if state.get("memory_prefix"):
            record["memory_prefix"] = state["memory_prefix"]
        self._save(task["db_id"])


class SchemaUpfront(Mechanism):
    """Reference condition: the full schema is given in the first message."""
    name = "schema_upfront"

    def task_context(self, task, state):
        db = state["backend"]
        lines = [f"{t}(" + ", ".join(f"{c} {ty}" for c, ty in db.columns(t)) + ")" for t in db.tables()]
        return "Database schema:\n" + "\n".join(lines), ["schema_upfront"]


class SchemaPrefix(Mechanism):
    """Reference condition: the full schema as a fixed block at the end of the system
    prompt. The block is identical for every question on a database, so vLLM's prefix
    cache computes it once per database (unlike schema_upfront, whose schema sits after
    the question in the first user message and is recomputed for every question).
    This is the fair cache-aware baseline for db_memory_prefix and the shared board."""
    name = "schema_prefix"

    def task_context(self, task, state):
        db = state["backend"]
        lines = [f"{t}(" + ", ".join(f"{c} {ty}" for c, ty in db.columns(t)) + ")" for t in db.tables()]
        state["schema_prefix"] = "\n\nDatabase schema:\n" + "\n".join(lines)
        return "", ["schema_prefix"]

    def transform_messages(self, messages, task, state):
        block = state.get("schema_prefix")
        if not block:
            return messages
        return [{"role": "system", "content": messages[0]["content"] + block}] + messages[1:]


def build_mechanisms(names, out_dir, args):
    mechs = []
    for n in [x.strip() for x in names.replace("+", ",").split(",") if x.strip() and x.strip() != "none"]:
        if n == "mask_obs":
            mechs.append(ObservationMasking(keep_last=args.mask_keep_last, trigger_chars=args.mask_trigger_chars))
        elif n == "error_hints":
            mechs.append(ErrorHints())
        elif n == "db_memory":
            mechs.append(DBMemory(os.path.join(out_dir, "memory"), budget_chars=args.memory_budget_chars,
                                  mode=args.memory_mode, load_dir=args.memory_load_dir,
                                  kinds=tuple(args.memory_kinds.split(","))))
        elif n == "db_memory_prefix":
            mechs.append(DBMemory(os.path.join(out_dir, "memory"), budget_chars=args.memory_prefix_budget_chars,
                                  mode=args.memory_mode, load_dir=args.memory_load_dir,
                                  kinds=tuple(args.memory_kinds.split(",")), placement="prefix"))
        elif n == "dedup_actions":
            mechs.append(DedupActions())
        elif n == "loop_stop":
            mechs.append(LoopStop())
        elif n == "short_thoughts":
            mechs.append(ShortThoughts())
        elif n == "schema_upfront":
            mechs.append(SchemaUpfront())
        elif n == "schema_prefix":
            mechs.append(SchemaPrefix())
        elif n in ("adaptive_thoughts", "no_thoughts"):
            from .reasoning_mechs import AdaptiveThoughts
            mechs.append(AdaptiveThoughts(always=(n == "no_thoughts")))
        elif n in ("branch_on_error", "branch_always"):
            from .reasoning_mechs import BranchOnError
            mechs.append(BranchOnError(k=getattr(args, "branch_k", 4), always=(n == "branch_always")))
        elif n in ("semantic_cache", "workflow_memory"):
            from .baselines import SemanticCache, WorkflowMemory
            mechs.append(SemanticCache() if n == "semantic_cache" else WorkflowMemory())
        elif n in ("singleflight", "singleflight_memo"):
            from .singleflight import SingleFlight
            mechs.append(SingleFlight(mode="memo" if n == "singleflight_memo" else "dedup",
                                      ttl_s=getattr(args, "singleflight_ttl", 30.0)))
        elif n == "interpretive_memory":
            from .interpretive_memory import build as build_interp
            mechs.append(build_interp(out_dir, args))
        elif n in ("reflection_memory", "reasoning_bank"):
            from .reflection_baselines import build as build_reflect
            mechs.append(build_reflect(n, out_dir, args))
        elif n == "learned_stop":
            from .learned_stop import LearnedStop
            mechs.append(LearnedStop(args.learned_stop_model, value=args.learned_stop_value))
        elif n == "maintained_memory_v5":
            from .maintained_memory_v5 import build as build_maintained_v5
            mechs.append(build_maintained_v5(out_dir, args))
        elif n in ("think_off", "think_on", "think_budget", "ugt_think", "ugt_think_probe", "think_mem_gate"):
            from .thinking_mechs import build as build_think
            mechs.append(build_think(n, args))
        elif n in ("spec_reasoning", "spec_reasoning_rel"):
            from .spec_reasoning import build as build_spec
            mechs.append(build_spec(n, out_dir, args, names))
        elif n == "reasoning_graph":
            from .reasoning_graph import build as build_graph
            mechs.append(build_graph(out_dir, args))
        elif n == "controller":
            from .controller import build as build_controller
            mechs.append(build_controller(args))
        elif n == "plan_cache":
            from .reasoning_mechs import PlanCache
            mechs.append(PlanCache(os.path.join(out_dir, "plans")))
        elif n in ("submit_draft", "submit_gate", "think_before_sql", "trust_memory", "loop_stop_strict"):
            from . import submit_mechs as sm
            mechs.append({"submit_draft": sm.SubmitDraft, "submit_gate": sm.SubmitGate,
                          "think_before_sql": sm.ThinkBeforeSQL, "trust_memory": sm.TrustMemory,
                          "loop_stop_strict": sm.LoopStopStrict}[n]())
        elif n in ("ugt", "ugt_probe"):
            from .submit_mechs import UncertaintyGatedThinking
            mechs.append(UncertaintyGatedThinking(tau_run=args.ugt_tau_run, tau_explore=args.ugt_tau_explore,
                                                  tau_submit=args.ugt_tau_submit, probe_only=(n == "ugt_probe")))
        elif n == "typed_thoughts":
            from .submit_mechs import TypedThoughts
            mechs.append(TypedThoughts())
        elif n == "db_memory_v5":
            from .memory_v5 import DBMemoryV5
            mechs.append(DBMemoryV5(os.path.join(out_dir, "memory"), verify_joins=not args.memory_no_verify_joins,
                                    rich=not args.memory_no_rich, echo_chars=args.memory_echo_chars,
                                    budget_chars=args.memory_prefix_budget_chars, mode=args.memory_mode,
                                    load_dir=args.memory_load_dir, kinds=tuple(args.memory_kinds.split(","))))
        elif n == "maintained_memory":
            from .maintained_memory import build as build_maintained
            mechs.append(build_maintained(out_dir, args))
        else:
            raise ValueError(f"unknown mechanism {n}")
    return mechs
