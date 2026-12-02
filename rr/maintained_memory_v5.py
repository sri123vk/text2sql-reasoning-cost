"""maintained_memory_v5: the maintained memory of rr/maintained_memory.py built on db_memory_v5.

MaintainedMemoryV5 = MaintainedMemory (policies none | flush | invalidate | refresh, layouts
append | grouped, granularity column | table, on_change, maintain_log.jsonl) composed with
DBMemoryV5 (key-join verification at admission, rich schema facts with one example value per
column, column-location facts; echo off by default). Class order: MaintainedMemoryV5 ->
MaintainedMemory -> DBMemoryV5 -> DBMemory, so construction, admission (observe_step) and
storage are inherited; this module adds only what the new fact kinds need.

Fact kinds and defining queries (extends the table in rr/maintained_memory.py):

  kind      fact id         defining query (refresh)                          depends on
  tables    tables          list_tables                                       catalog
  schema    schema:<t>      describe_table <t>; with rich=True also one       table:<t>, data:<t>
                            example per column from SELECT * FROM <t>
                            ORDER BY rowid LIMIT 20 (first non-empty cell)
  values    values:<t>.<c>  SELECT DISTINCT <c> FROM <t> ORDER BY <c> LIMIT k  col:<t>.<c>, table:<t>
  join      join:<a = b>    the one-row join test AND the key-join check       col/table keys of both sides
                            (DBMemoryV5._key_join, re-run, never cached
                            across a change)
  failure   failure:<x>     catalog lookup                                    catalog
  loc       loc:<c>         catalog lookup: tables that have column c          catalog
                            (kept if 1-3 tables do, else dropped)
  echo      echo:<qid>      none (the agent's own earlier turns)               * (any change)

  data:<t> is touched by rows:<t>, table:<t> and col:<t>.<any column>: an example value can
  change with any column or row of the table. Echo text cannot be recomputed and may quote
  old names or values, so any change on the database drops it (invalidate and refresh).

Determinism (docs/research/theory.md, R1 "What breaks it" 1): every defining query above is
deterministic, also under multi-threaded DuckDB (ORDER BY on the values query, ORDER BY rowid
on the example sampling; catalog queries are ordered in rr/db.py; checks are boolean), and
admission uses the same deterministic sampling for rich schema facts. In addition, a values
fact whose list is complete (no trailing ' ...') is kept as is when the refreshed value set is
the same set (the agent may have listed the values in another order). So refreshing with no
data change rewrites nothing; the one exception is a truncated values fact the agent wrote from
its own (unordered) query, which the first refresh normalizes to the first k values in order.

Delta-level keys (theory R1, Corollary 1a, refinement 1; option delta=True, granularity column
only). A delete cannot add values, so a values fact hit only through rows:<t> by a pure delete
(change kind 'delete', or every statement a DELETE, and touched only rows:* keys) keeps its
exact text iff every listed value still occurs in <t> and, if the list ends in ' ...', more
distinct values than listed remain. on_change runs after the change is applied, so this is
checked on the new state with one aggregate query (equivalent to count_v(t) - count_v(delta) > 0
for each listed value, without needing the delete's predicate). Such a fact is 'spared': not
counted as affected, kept by invalidate, not recomputed by refresh. Not covered (they stay
affected): inserts (a new value can enter the first k or make a complete list incomplete),
joins (a delete can lower key-join containment), rich schema facts (a delete can remove the
example row), values that are NULL or were cut at 80 characters, and changes that also touch
col:/table:/catalog keys. Caveat: listed values are split on ', ', so a value containing ', '
cannot be checked exactly; the check then usually fails (not spared), which is safe.
"""
import os
import time

from .db import qident
from .maintained_memory import LAYOUTS, POLICIES, MaintainedMemory, affected, fact_deps
from .memory_v5 import DBMemoryV5
from .mechanisms import _sql_name, _words
from .shared_board import check_fact

_GROUP_RANK_V5 = {"tables": 0, "failure": 1, "loc": 1, "join": 2, "schema": 3, "values": 4, "echo": 5}


def fact_deps_v5(fid, fact, rich=True):
    """Dependency keys of one fact, including the v5 kinds (see the module docstring)."""
    kind = fact["kind"]
    if kind == "loc":
        return {"catalog"}
    if kind == "echo":
        return {"*"}
    deps = fact_deps(fid, fact)
    if kind == "schema" and rich:
        deps.add("data:" + fid.split(":", 1)[1].lower())
    return deps


def affected_v5(deps, touched):
    touched = {k.lower() for k in touched}
    plain = set()
    for d in deps:
        if d == "*":
            if touched:
                return True
        elif d.startswith("data:"):
            t = d[5:]
            if f"rows:{t}" in touched or f"table:{t}" in touched or \
                    any(k.startswith("col:") and k[4:].rpartition(".")[0] == t for k in touched):
                return True
        else:
            plain.add(d)
    return affected(plain, touched)


def is_pure_delete(change):
    if any(not k.lower().startswith("rows:") for k in change.get("touched", [])):
        return False
    if change.get("kind") == "delete":
        return True
    sqls = change.get("sql") or []
    sqls = sqls if isinstance(sqls, list) else [sqls]
    return bool(sqls) and all(s.strip().upper().startswith("DELETE") for s in sqls)


def _split_values(text):
    head, _, rest = text.partition(" values: ")
    more = rest.endswith(" ...")
    body = rest[:-4] if more else rest
    return head, [v.strip() for v in body.split(", ") if v.strip()], more


class MaintainedMemoryV5(MaintainedMemory, DBMemoryV5):
    name = "maintained_memory_v5"

    def __init__(self, store_dir, log_path, policy="refresh", layout="append", granularity="column",
                 delta=False, **kw):
        super().__init__(store_dir, log_path, policy=policy, layout=layout, granularity=granularity, **kw)
        self.delta = delta

    # -- deterministic rich schema fact (admission and refresh) ----------------------
    def _rich_schema(self, t, db):
        cols = db.columns(t)
        ex = {}
        r = db.execute(f"SELECT * FROM {qident(t)} ORDER BY rowid LIMIT 20", max_rows=20, timeout_s=10)
        if not r.error:
            for i, c in enumerate(r.columns):
                for row in r.rows:
                    if row[i] is not None and str(row[i]).strip() != "":
                        v = str(row[i])
                        ex[c] = (v[:24] + "...") if len(v) > 24 else v
                        break
        parts = []
        for c, ty in cols:
            e = ex.get(c)
            parts.append(f"{_sql_name(c)} {ty}" + (f" e.g. {e!r}" if e is not None else ""))
        return (f"{_sql_name(t)}(" + ", ".join(parts) + ")",
                _words(t) | set().union(*[_words(c) for c, _ in cols]))

    def observe_step(self, task, step, state):
        if self.mode == "online" and self.rich and step["action"] == "describe_table" and not step["tool"]["error"]:
            db = state["backend"]
            t = db.resolve_table(step.get("arg", ""))
            if t:
                text, keys = self._rich_schema(t, db)
                self._put(self._store(task["db_id"]), f"schema:{t}", "schema", text, keys, task["question_id"])
                return
        super().observe_step(task, step, state)  # DBMemoryV5: loc facts, key-join filter, the rest

    # -- the cached block: v5 budgets (facts and echo separately, skip if it does not fit),
    #    in the order of the layout ------------------------------------------------------
    def _ordered(self, store):
        items = list(store.items())
        if self.layout == "grouped":
            idx = {fid: i for i, (fid, _) in enumerate(items)}
            items.sort(key=lambda kv: (_GROUP_RANK_V5.get(kv[1]["kind"], 9), idx[kv[0]]))
        return items

    def task_context(self, task, state):
        store = self._store(task["db_id"])
        if not store:
            state.pop("memory_prefix", None)
            return "", []
        lines, used_f, used_e, chosen = [], 0, 0, []
        for fid, f in self._ordered(store):
            if f["kind"] == "echo":
                t = "[earlier work, may contain mistakes] " + f["text"]
                if used_e + len(t) <= self.echo_chars:
                    lines.append(t)
                    used_e += len(t)
                    chosen.append(fid)
                continue
            t = "- " + f["text"]
            if used_f + len(t) <= self.budget_chars:
                lines.append(t)
                used_f += len(t)
                chosen.append(fid)
        state["memory_prefix"] = ("\n\nNotes about this database from earlier questions (taken from previous "
                                  "query results; may be incomplete):\n" + "\n".join(lines))
        return "", chosen

    # -- defining queries (refresh) ------------------------------------------------------
    def _recompute(self, fid, fact, db):
        kind = fact["kind"]
        if kind == "schema" and self.rich:
            t = db.resolve_table(fid.split(":", 1)[1])
            return self._rich_schema(t, db)[0] if t else None
        if kind == "join":
            ok, _ = check_fact("join", fact["text"], db)
            cond = fact["text"][5:] if fact["text"].startswith("join ") else fact["text"]
            if ok and self.verify_joins:
                ok = self._key_join(cond, db)
            return fact["text"] if ok else None
        if kind == "loc":
            col = fid.split(":", 1)[1]
            homes = [t for t in db.tables() if col.lower() in {c.lower() for c, _ in db.columns(t)}]
            if not 1 <= len(homes) <= 3:
                return None
            name = next(c for c, _ in db.columns(homes[0]) if c.lower() == col.lower())
            return f"column {_sql_name(name)} is in table(s) " + ", ".join(_sql_name(h) for h in homes)
        if kind == "echo":
            return None
        return super()._recompute(fid, fact, db)

    @staticmethod
    def _same(fact, new):
        if new == fact["text"]:
            return True
        if fact["kind"] == "values":
            h0, v0, m0 = _split_values(fact["text"])
            h1, v1, m1 = _split_values(new)
            # a complete list with the same set of values: only the order differs
            return h0 == h1 and not m0 and not m1 and sorted(v0) == sorted(v1)
        return False

    # -- delta-level keys ------------------------------------------------------------------
    def _delta_spared(self, fid, fact, change, db):
        if not self.delta or self.granularity != "column" or fact["kind"] != "values" or not is_pure_delete(change):
            return False
        head, vals, more = _split_values(fact["text"])
        if not vals or any(v in ("NULL", "None") or v.endswith("...") for v in vals):
            return False
        t_txt, _, c_txt = head.rpartition(".")
        t = db.resolve_table(t_txt)
        col = t and next((c for c, _ in db.columns(t) if c.lower() == c_txt.lower()), None)
        if not col:
            return False
        want = sorted(set(vals))
        lits = ", ".join("'" + v.replace("'", "''") + "'" for v in want)
        cv = f"CAST({qident(col)} AS VARCHAR)"
        r = db.execute(f"SELECT COUNT(DISTINCT CASE WHEN {cv} IN ({lits}) THEN {cv} END), "
                       f"COUNT(DISTINCT {qident(col)}) FROM {qident(t)}", max_rows=1, timeout_s=10)
        if r.error or not r.rows:
            return False
        present, total = r.rows[0]
        if present != len(want):
            return False  # a listed value is gone
        return not (more and total <= len(vals))  # the ' ...' would go

    # -- the change hook ---------------------------------------------------------------------
    def on_change(self, db_id, change, db):
        t0 = time.perf_counter()
        raw = set(change.get("touched", []))
        touched = set(raw)
        if self.granularity == "table":
            for k in list(touched):
                if k.startswith(("col:", "rows:", "table:")):
                    body = k.split(":", 1)[1]
                    t = body.rpartition(".")[0] if k.startswith("col:") else body
                    touched |= {f"table:{t}", f"rows:{t}"}
        self._join_cache.clear()  # key-join results were computed on the old state
        store = self._store(db_id)  # takes self._lock itself (not re-entrant)
        with self._lock:
            n_before = len(store)
            hit, spared = [], []
            for fid, f in store.items():
                if affected_v5(fact_deps_v5(fid, f, self.rich), touched):
                    if self.policy in ("invalidate", "refresh") and self._delta_spared(fid, f, change, db):
                        spared.append(fid)
                    else:
                        hit.append(fid)
            dropped, refreshed, unchanged = [], [], []
            if self.policy == "flush":
                dropped = list(store)
                store.clear()
            elif self.policy == "invalidate":
                for fid in hit:
                    del store[fid]
                dropped = hit
            elif self.policy == "refresh":
                for fid in hit:
                    new = self._recompute(fid, store[fid], db)
                    if new is None:
                        del store[fid]
                        dropped.append(fid)
                    elif not self._same(store[fid], new):
                        store[fid]["text"] = new  # in place: the fact keeps its position
                        store[fid]["refreshed"] = store[fid].get("refreshed", 0) + 1
                        refreshed.append(fid)
                    else:
                        unchanged.append(fid)
        if self.mode == "online":
            self._save(db_id)
        self._log({"db_id": db_id, "change_id": change.get("id"), "policy": self.policy,
                   "touched": sorted(touched), "n_facts_before": n_before, "n_affected": len(hit),
                   "n_dropped": len(dropped), "n_refreshed": len(refreshed), "n_unchanged": len(unchanged),
                   "n_delta_spared": len(spared), "maint_s": round(time.perf_counter() - t0, 5),
                   "dropped": dropped, "refreshed": refreshed, "delta_spared": spared})


def build(out_dir, args, placement="prefix"):
    return MaintainedMemoryV5(
        os.path.join(out_dir, "memory"), os.path.join(out_dir, "maintain_log.jsonl"),
        policy=args.maintain_policy, layout=args.memory_layout,
        granularity=getattr(args, "maintain_granularity", "column"),
        delta=getattr(args, "maintain_delta", False),
        verify_joins=not getattr(args, "memory_no_verify_joins", False),
        rich=not getattr(args, "memory_no_rich", False),
        echo_chars=getattr(args, "memory_echo_chars", 0),
        budget_chars=args.memory_prefix_budget_chars, mode=args.memory_mode,
        load_dir=args.memory_load_dir, kinds=tuple(args.memory_kinds.split(",")), placement=placement)


__all__ = ["MaintainedMemoryV5", "fact_deps_v5", "affected_v5", "is_pure_delete", "build", "POLICIES", "LAYOUTS"]
