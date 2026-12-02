"""Agent memory maintained like a materialized view (evolving-database experiments).

Every fact in the per-database memory (DBMemory) is derived from database state by a
"defining query", the tool call the agent made when it learned the fact:

  kind      fact id            defining query                       depends on
  tables    tables             list_tables                          catalog
  schema    schema:<t>         describe_table <t>                   table:<t>
  values    values:<t>.<c>     SELECT DISTINCT <c> FROM <t> ORDER BY <c>  col:<t>.<c>, table:<t>
  join      join:<a.x = b.y>   one-row test of the join             col:<a>.<x>, col:<b>.<y>, table:<a>, table:<b>
  failure   failure:<name>     catalog lookup ("no column X")       catalog

The harness applies changes to the database between questions. Each change lists
the dependency keys it touches:

  catalog        a table or column was added, dropped or renamed anywhere
  table:<t>      the schema of table t changed (or t was renamed or dropped)
  col:<t>.<c>    the values of column c of t changed
  rows:<t>       rows of t were inserted or deleted (touches every column of t)

A fact is affected by a change when one of its dependencies is touched:
  catalog   <- catalog
  table:t   <- table:t
  col:t.c   <- col:t.c, rows:t, table:t

Maintenance policies (what happens to the memory when the database changes):
  none        facts are never updated (stale memory)
  flush       the whole store of the database is dropped (rebuild from scratch: the
              agent relearns everything)
  invalidate  only affected facts are dropped
  refresh     affected facts are recomputed by re-running their defining query
              (incremental view maintenance); a fact whose query now fails or returns
              nothing is dropped. Every defining query is deterministic (the values query
              has ORDER BY), so a refresh with no data change never rewrites a fact.

Layouts of the cached prefix block (placement='prefix'):
  append      facts in learned order (the v3 db_memory_prefix layout)
  grouped     facts ordered by how likely they are to change: catalog-level facts first,
              then schema, joins, failures, and column values last, each group in learned
              order. A data change then rewrites only the tail of the block, so the prefix
              cache keeps everything before it.

Every change and its maintenance cost (facts affected, dropped, refreshed, DB time)
is written to <out>/maintain_log.jsonl.
"""
import json
import os
import threading
import time

from .db import qident
from .mechanisms import DBMemory, _sql_name
from .shared_board import check_fact
from .tools import _cell

POLICIES = ("none", "flush", "invalidate", "refresh")
LAYOUTS = ("append", "grouped")
_GROUP_RANK = {"tables": 0, "schema": 1, "join": 2, "failure": 3, "values": 4}


def _split_tc(s):
    t, _, c = s.rpartition(".")
    return t.strip().lower(), c.strip().lower()


def fact_deps(fid, fact):
    """Dependency keys of one fact (see the module docstring)."""
    kind = fact["kind"]
    if kind in ("tables", "failure"):
        return {"catalog"}
    if kind == "schema":
        return {"table:" + fid.split(":", 1)[1].lower()}
    if kind == "values":
        t, c = _split_tc(fid.split(":", 1)[1])
        return {f"col:{t}.{c}", f"table:{t}"}
    if kind == "join":
        cond = fid.split(":", 1)[1]
        left, _, right = cond.partition(" = ")
        out = set()
        for side in (left, right):
            t, c = _split_tc(side)
            if t and c:
                out |= {f"col:{t}.{c}", f"table:{t}"}
        return out or {"catalog"}
    return {"catalog"}


def affected(deps, touched):
    """True if a change touching `touched` can change a fact with dependencies `deps`."""
    touched = {k.lower() for k in touched}
    for d in deps:
        if d in touched:
            return True
        if d.startswith("col:"):
            t = d[4:].rpartition(".")[0]
            if f"rows:{t}" in touched or f"table:{t}" in touched:
                return True
    return False


class MaintainedMemory(DBMemory):
    name = "maintained_memory"

    def __init__(self, store_dir, log_path, policy="refresh", layout="append", granularity="column", **kw):
        if policy not in POLICIES:
            raise ValueError(f"unknown maintenance policy {policy!r}")
        if layout not in LAYOUTS:
            raise ValueError(f"unknown layout {layout!r}")
        kw.setdefault("placement", "prefix")
        super().__init__(store_dir, **kw)
        self.policy = policy
        self.layout = layout
        # 'table': a change to any column or row of a table affects every fact on that table
        # (schema, values, joins), the coarse alternative to column-level dependencies
        self.granularity = granularity
        self._log_path = log_path
        self._log_lock = threading.Lock()

    # -- layout ------------------------------------------------------------------
    def _ordered(self, store):
        items = list(store.items())
        if self.layout == "grouped":
            idx = {fid: i for i, (fid, _) in enumerate(items)}
            items.sort(key=lambda kv: (_GROUP_RANK.get(kv[1]["kind"], 9), idx[kv[0]]))
        return items

    def task_context(self, task, state):
        if self.placement != "prefix":
            return super().task_context(task, state)
        store = self._store(task["db_id"])
        if not store:
            state.pop("memory_prefix", None)
            return "", []
        lines, used, chosen = [], 0, []
        for fid, f in self._ordered(store):
            t = "- " + f["text"]
            if used + len(t) > self.budget_chars:
                break  # stop (not skip), as in DBMemory, so the block only grows at its end
            lines.append(t)
            used += len(t)
            chosen.append(fid)
        state["memory_prefix"] = ("\n\nNotes about this database from earlier questions (taken from "
                                  "previous query results; may be incomplete):\n" + "\n".join(lines))
        return "", chosen

    # -- defining queries (refresh) ---------------------------------------------
    def _recompute(self, fid, fact, db):
        """Re-run the fact's defining query. Return the new text, or None to drop it."""
        kind = fact["kind"]
        if kind == "tables":
            return "Tables: " + ", ".join(db.tables())
        if kind == "schema":
            t = db.resolve_table(fid.split(":", 1)[1])
            if not t:
                return None
            cols = db.columns(t)
            return f"{_sql_name(t)}(" + ", ".join(f"{_sql_name(c)} {ty}" for c, ty in cols) + ")"
        if kind == "values":
            head = fact["text"].partition(" values: ")[0]
            t_txt, _, c_txt = head.rpartition(".")
            t = db.resolve_table(t_txt)
            if not t:
                return None
            col = next((c for c, _ in db.columns(t) if c.lower() == c_txt.lower()), None)
            if col is None:
                return None
            # ORDER BY: the defining query must be deterministic (multi-threaded DuckDB returns
            # DISTINCT rows in varying order), else a refresh rewrites facts with no data change
            r = db.execute(f"SELECT DISTINCT {qident(col)} FROM {qident(t)} ORDER BY {qident(col)} "
                           f"LIMIT {self.max_values + 1}",
                           max_rows=self.max_values + 1, timeout_s=10)
            if r.error or not r.rows:
                return None
            vals = [_cell(row[0], 80) for row in r.rows[: self.max_values]]
            more = " ..." if len(r.rows) > self.max_values else ""
            return f"{head} values: " + ", ".join(vals) + more
        if kind in ("join", "failure"):
            ok, text = check_fact(kind, fact["text"], db)
            return text if ok else None
        return None

    # -- the change hook ---------------------------------------------------------
    def on_change(self, db_id, change, db):
        t0 = time.perf_counter()
        touched = set(change.get("touched", []))
        if self.granularity == "table":
            for k in list(touched):
                if k.startswith(("col:", "rows:", "table:")):
                    body = k.split(":", 1)[1]
                    t = body.rpartition(".")[0] if k.startswith("col:") else body
                    touched |= {f"table:{t}", f"rows:{t}"}
        store = self._store(db_id)  # takes self._lock itself (not re-entrant)
        with self._lock:
            n_before = len(store)
            hit = [fid for fid, f in store.items() if affected(fact_deps(fid, f), touched)]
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
                    elif new != store[fid]["text"]:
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
                   "maint_s": round(time.perf_counter() - t0, 5),
                   "dropped": dropped, "refreshed": refreshed})

    def _log(self, rec):
        rec = {"t": round(time.time(), 3)} | rec
        with self._log_lock:
            with open(self._log_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, default=str) + "\n")


def build(out_dir, args, placement="prefix"):
    return MaintainedMemory(os.path.join(out_dir, "memory"), os.path.join(out_dir, "maintain_log.jsonl"),
                            policy=args.maintain_policy, layout=args.memory_layout,
                            granularity=getattr(args, "maintain_granularity", "column"),
                            budget_chars=args.memory_prefix_budget_chars, mode=args.memory_mode,
                            load_dir=args.memory_load_dir, kinds=tuple(args.memory_kinds.split(",")),
                            placement=placement)
