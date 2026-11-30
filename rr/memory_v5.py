"""db_memory_v5: the prefix-placed per-database memory (db_memory_prefix) with three changes
motivated by the v4 review (heldout v4 trajectories; see results.md):

1. verify_joins: a join fact is stored only if it is a key join on the data: one side's
   column is unique in its table and >= 90% of the other side's distinct non-null values
   occur in it. v4: the wrong fact "join badges.UserId = users.AccountId" (it returns rows,
   but gold joins users.Id) sat in the codebase_community prefix for 35 of 38 heldout
   questions in combo; all 7 predictions that used it were wrong.
2. rich: schema facts carry one example value per column (describe_table shows examples,
   the old schema fact did not; 77-80% of describe calls in combo were for tables already in
   memory), and a binder error "T has no column c" where c exists in other tables becomes a
   column-location fact "column 'c' is in table X" (71 of 85 unknown-column errors in
   combo_ngram named a real column bound to the wrong table).
3. echo_chars: the agent's own raw turns (Thought/Action/Action Input, no observations) of
   earlier questions on the database that ended in a submit returning rows are appended to
   the cached block, up to echo_chars characters. vLLM's n-gram (prompt-lookup) drafter only
   copies from the current prompt; with the echo in the prompt it can draft text the agent
   wrote on earlier questions (offline replay: 1.63 -> 2.00 tokens per decode pass at ~2k
   tokens). Built from the agent's own outputs only, never gold.

The block stays append-only: an entry's inclusion depends only on earlier entries (facts and
echo have separate budgets and an entry that does not fit is skipped), so the cached prefix
of earlier questions is never rewritten.
"""
from .db import qident
from .mechanisms import DBMemory, _UNKNOWN_PATTERNS, _sql_name, _words
from . import sqlutil


class DBMemoryV5(DBMemory):
    name = "db_memory_v5"

    def __init__(self, store_dir, verify_joins=True, rich=True, echo_chars=0, **kw):
        kw.setdefault("placement", "prefix")
        super().__init__(store_dir, **kw)
        self.verify_joins = verify_joins
        self.rich = rich
        self.echo_chars = echo_chars
        self._join_cache = {}

    # -- join verification ---------------------------------------------------------
    def _key_join(self, cond, db):
        if cond in self._join_cache:
            return self._join_cache[cond]
        ok = False
        try:
            left, _, right = cond.partition(" = ")
            ta, _, ca = left.rpartition(".")
            tb, _, cb = right.rpartition(".")
            ra, rb = db.resolve_table(ta), db.resolve_table(tb)
            if ra and rb and ca and cb:
                def uniq(t, c):
                    r = db.execute(f"SELECT COUNT({qident(c)}) = COUNT(DISTINCT {qident(c)}) FROM {qident(t)}",
                                   max_rows=1, timeout_s=10)
                    return (not r.error) and bool(r.rows and r.rows[0][0])

                def contained(t_from, c_from, t_to, c_to):
                    r = db.execute(
                        f"SELECT AVG(CASE WHEN x IN (SELECT {qident(c_to)} FROM {qident(t_to)}) THEN 1.0 ELSE 0 END) "
                        f"FROM (SELECT DISTINCT {qident(c_from)} AS x FROM {qident(t_from)} "
                        f"WHERE {qident(c_from)} IS NOT NULL)", max_rows=1, timeout_s=10)
                    return (not r.error) and r.rows and r.rows[0][0] is not None and float(r.rows[0][0]) >= 0.9

                ua, ub = uniq(ra, ca), uniq(rb, cb)
                if ua and ub:
                    # 1:1 join of two unique columns: two surrogate 'id' columns overlap by
                    # accident (superhero.id = superpower.id passes containment), so reject
                    # id = id across tables; natural keys (frpm.CDSCode = schools.CDSCode,
                    # satscores.cds = schools.CDSCode) need containment in one direction
                    ok = (not (ca.lower() == "id" and cb.lower() == "id")
                          and (contained(ra, ca, rb, cb) or contained(rb, cb, ra, ca)))
                else:
                    ok = (ub and contained(ra, ca, rb, cb)) or (ua and contained(rb, cb, ra, ca))
        except Exception:  # noqa: BLE001
            ok = False
        self._join_cache[cond] = ok
        return ok

    # -- writes ----------------------------------------------------------------------
    def observe_step(self, task, step, state):
        if self.mode != "online":
            return
        db = state["backend"]
        a, arg, tool, obs = step["action"], step.get("arg", ""), step["tool"], step["obs"]
        store = self._store(task["db_id"])
        qid = task["question_id"]
        if self.rich and a == "describe_table" and not tool["error"]:
            t = db.resolve_table(arg)
            if t:
                cols = db.columns(t)
                ex = {}
                r = db.execute(f"SELECT * FROM {qident(t)} LIMIT 20", max_rows=20, timeout_s=10)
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
                self._put(store, f"schema:{t}", "schema", f"{_sql_name(t)}(" + ", ".join(parts) + ")",
                          _words(t) | set().union(*[_words(c) for c, _ in cols]), qid)
                return
        if self.rich and a in ("run_sql", "submit") and tool["error"]:
            for p in _UNKNOWN_PATTERNS:
                m = p.search(obs)
                if m and "table" not in p.pattern.lower():
                    bad = sqlutil.unquote(m.group(1).split(".")[-1])
                    homes = [t for t in db.tables() if bad.lower() in {c.lower() for c, _ in db.columns(t)}]
                    if 1 <= len(homes) <= 3:
                        self._put(store, f"loc:{bad.lower()}", "loc",
                                  f"column {_sql_name(bad)} is in table(s) " + ", ".join(_sql_name(h) for h in homes),
                                  _words(bad), qid)
                    break
        if self.verify_joins and a in ("run_sql", "submit") and not tool["error"] and tool["n_rows"]:
            # let the parent store everything else, then drop joins that are not key joins
            before = set(store)
            super().observe_step(task, step, state)
            for fid in [f for f in list(store) if f not in before and f.startswith("join:")]:
                if not self._key_join(store[fid]["text"][5:], db):
                    del store[fid]
            return
        super().observe_step(task, step, state)

    def _put(self, store, fid, kind, text, keys, qid):
        if kind in ("loc", "echo"):
            if fid not in store:
                store[fid] = {"kind": kind, "text": text, "keys": sorted(keys), "source_qid": qid, "hits_written": 1}
            return
        super()._put(store, fid, kind, text, keys, qid)

    def task_end(self, task, record, state):
        if self.echo_chars and self.mode == "online":
            steps = record["steps"]
            last = steps[-1] if steps else None
            if last and last["action"] == "submit" and not last["tool"]["error"] and last["tool"]["n_rows"]:
                body = "\n".join(s["raw"] for s in steps if s.get("action") != "format_error")
                store = self._store(task["db_id"])
                self._put(store, f"echo:{task['question_id']}", "echo",
                          f"Earlier question: {task['question']}\n{body}", set(), task["question_id"])
        super().task_end(task, record, state)

    # -- the cached block ------------------------------------------------------------
    def task_context(self, task, state):
        store = self._store(task["db_id"])
        if not store:
            return "", []
        # one list in learned order (facts and echo interleaved), so a new entry only ever
        # extends the end of the block; skipping an entry that does not fit is append-stable
        lines, used_f, used_e, chosen = [], 0, 0, []
        for fid, f in store.items():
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
