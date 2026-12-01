"""Scope 3: a per-database fact board shared by concurrent agents.

Builds on DBMemory (scope 2) and adds the three things scope 3 studies:

1. Sharing. One SharedBoard instance per run is used by every agent on a
   database (memory=shared); memory=private gives each agent its own instance.
2. Publication policy: when facts written by one agent become visible to others.
     question   - an agent sees the board as it was when its question started
                  (the block stays fixed for the whole question).
     epoch:K    - facts collect in a pending list and are published K at a time,
                  so the shared prefix changes less often (fewer cache misses).
     immediate  - the prefix block is rebuilt before every LLM call, so new facts
                  appear mid-question (and invalidate cached work after the block).
3. Verification by the database before a fact is admitted (verify=on):
     tables, schema  - taken from tool output / the catalog: true by construction
     failure         - "no column/table named X": admitted only if no table or
                       column in the database has that name (v3 rule)
     values          - each listed value is checked to exist in the column;
                       only confirmed values are kept, the fact is dropped if none
     join            - the join condition alone is run (LIMIT 1) and must return a row
   verify=off stores what the agent's queries suggest without these checks (the v2
   behaviour). In both modes every candidate fact is checked in the shadow and the
   outcome logged, so the false-fact rate can be measured without changing behaviour.

Every admit / reject / publish event goes to <out>/board_log.jsonl.
"""
import json
import os
import threading
import time

from . import sqlutil
from .db import qident
from .mechanisms import DBMemory, _UNKNOWN_PATTERNS


def check_fact(kind, text, db):
    """Return (ok, new_text). new_text may drop unconfirmed values."""
    try:
        if kind in ("tables", "schema"):
            return True, text
        if kind == "failure":
            # text: "no column named 'x' exists in this database"
            bad = text.split("'")[1] if "'" in text else ""
            is_table = " table " in f" {text} "
            names = db.tables() if is_table else {c for t in db.tables() for c, _ in db.columns(t)}
            return bad.lower() not in {n.lower() for n in names}, text
        if kind == "values":
            head, _, rest = text.partition(" values: ")
            t, _, c = head.rpartition(".")
            more = rest.endswith(" ...")
            vals = [v.strip() for v in (rest[:-4] if more else rest).split(", ") if v.strip()]
            real = db.resolve_table(t)
            if not real:
                return False, text
            ok = []
            for v in vals:
                if v in ("NULL", "None") or v.endswith("..."):
                    continue  # truncated cells and NULL cannot be checked by equality
                lit = "'" + v.replace("'", "''") + "'"
                r = db.execute(f"SELECT 1 FROM {qident(real)} WHERE CAST({qident(c)} AS VARCHAR) = {lit} LIMIT 1",
                               max_rows=1, timeout_s=10)
                if not r.error and r.rows:
                    ok.append(v)
            if not ok:
                return False, text
            return True, f"{head} values: " + ", ".join(ok) + (" ..." if more or len(ok) < len(vals) else "")
        if kind == "join":
            cond = text[5:] if text.startswith("join ") else text
            left, _, right = cond.partition(" = ")
            ta, _, ca = left.rpartition(".")
            tb, _, cb = right.rpartition(".")
            ra, rb = db.resolve_table(ta), db.resolve_table(tb)
            if not (ra and rb and ca and cb):
                return False, text
            r = db.execute(f"SELECT 1 FROM {qident(ra)} AS a JOIN {qident(rb)} AS b "
                           f"ON a.{qident(ca)} = b.{qident(cb)} LIMIT 1", max_rows=1, timeout_s=10)
            return (not r.error and bool(r.rows)), text
    except Exception:  # noqa: BLE001 - a failed check counts as not verified
        return False, text
    return True, text


class SharedBoard(DBMemory):
    name = "shared_board"

    def __init__(self, store_dir, log_path, publish="question", verify=True, owner="shared",
                 strict_joins=False, **kw):
        super().__init__(store_dir, **kw)
        self.verify = verify
        self.strict_joins = strict_joins  # join facts must be key joins (rr/memory_v5.py)
        self._key_checker = None
        self.owner = owner
        if publish.startswith("epoch:"):
            self.policy, self.epoch_k = "epoch", max(1, int(publish.split(":", 1)[1]))
        elif publish in ("question", "immediate"):
            self.policy, self.epoch_k = publish, None
        else:
            raise ValueError(f"unknown publish policy {publish!r}")
        self._board_lock = threading.RLock()
        self._pending = {}      # db_id -> list of (fid, entry) waiting for publication
        self._version = {}      # db_id -> number of publish events
        self._tl = threading.local()
        self._log_path = log_path
        self._log_lock = threading.Lock()
        self.stats = {"admitted": {}, "rejected": {}, "shadow_false": {}, "shadow_checked": {}}

    # -- logging -----------------------------------------------------------------
    def _log(self, ev, **kw):
        rec = {"t": round(time.time(), 3), "ev": ev, "owner": self.owner} | kw
        with self._log_lock:
            with open(self._log_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, default=str) + "\n")

    def _bump(self, key, kind):
        d = self.stats[key]
        d[kind] = d.get(kind, 0) + 1

    # -- verification ------------------------------------------------------------
    def _check(self, kind, text, keys, db):
        if kind == "join" and self.strict_joins:
            if self._key_checker is None:
                import tempfile
                from .memory_v5 import DBMemoryV5
                self._key_checker = DBMemoryV5(tempfile.mkdtemp())
            cond = text[5:] if text.startswith("join ") else text
            return self._key_checker._key_join(cond, db), text
        return check_fact(kind, text, db)

    # -- writes ------------------------------------------------------------------
    def _put(self, store, fid, kind, text, keys, qid):
        if kind not in self.kinds:
            return
        db = getattr(self._tl, "backend", None)
        db_id = getattr(self._tl, "db_id", None)
        with self._board_lock:
            if fid in store or any(f == fid for f, _ in self._pending.get(db_id, [])):
                if fid in store:
                    store[fid]["hits_written"] = store[fid].get("hits_written", 1) + 1
                return
        ok, checked_text = self._check(kind, text, keys, db) if db is not None else (True, text)
        self._bump("shadow_checked", kind)
        if not ok:
            self._bump("shadow_false", kind)
        if self.verify and not ok:
            self._bump("rejected", kind)
            self._log("reject", db_id=db_id, fid=fid, kind=kind, text=text, qid=qid,
                      agent=getattr(self._tl, "agent", None))
            return
        final = checked_text if self.verify else text
        entry = {"kind": kind, "text": final, "keys": sorted(keys), "source_qid": qid,
                 "hits_written": 1, "verified": ok, "agent": getattr(self._tl, "agent", None)}
        with self._board_lock:
            self._bump("admitted", kind)
            self._log("admit", db_id=db_id, fid=fid, kind=kind, text=final, qid=qid,
                      verified=ok, agent=entry["agent"])
            if self.policy == "epoch":
                pend = self._pending.setdefault(db_id, [])
                pend.append((fid, entry))
                if len(pend) >= self.epoch_k:
                    self._publish(db_id, store)
            else:
                store[fid] = entry

    def _publish(self, db_id, store):
        pend = self._pending.get(db_id) or []
        for fid, entry in pend:
            store.setdefault(fid, entry)
        self._pending[db_id] = []
        self._version[db_id] = self._version.get(db_id, 0) + 1
        self._log("publish", db_id=db_id, version=self._version[db_id], n_facts=len(store))

    # -- hooks -------------------------------------------------------------------
    def task_context(self, task, state):
        with self._board_lock:
            self._store(task["db_id"])
            notes, chosen = super().task_context(task, state)
            state["board_n_at_start"] = len(self._store(task["db_id"]))
            state["board_version_at_start"] = self._version.get(task["db_id"], 0)
        return notes, chosen

    def transform_messages(self, messages, task, state):
        if self.policy == "immediate" and self.placement == "prefix":
            with self._board_lock:
                super().task_context(task, state)  # rebuilds state["memory_prefix"] from the live board
        return super().transform_messages(messages, task, state)

    def observe_step(self, task, step, state):
        self._tl.backend = state["backend"]
        self._tl.db_id = task["db_id"]
        self._tl.agent = state.get("agent_id", getattr(self._tl, "agent", None))
        if step["action"] in ("run_sql", "submit") and step["tool"]["error"]:
            # Every unknown-name error is a candidate "does not exist" fact. _put checks it
            # against the catalog (shadow check always; rejection only with verify=on), so
            # verify=off reproduces the v2 behaviour and verify=on the v3 rule.
            for p in _UNKNOWN_PATTERNS:
                m = p.search(step["obs"])
                if m:
                    bad = sqlutil.unquote(m.group(1).split(".")[-1])
                    what = "table" if "table" in p.pattern.lower() else "column"
                    store = self._store(task["db_id"])
                    self._put(store, f"failure:{bad.lower()}", "failure",
                              f"no {what} named '{bad}' exists in this database",
                              {bad.lower()}, task["question_id"])
                    break
            return
        super().observe_step(task, step, state)

    def task_end(self, task, record, state):
        record["board_n_at_start"] = state.get("board_n_at_start")
        record["board_version_at_start"] = state.get("board_version_at_start")
        with self._board_lock:
            super().task_end(task, record, state)

    def flush(self):
        """Publish anything still pending (end of run) and save every store."""
        with self._board_lock:
            for db_id in list(self._pending):
                if self._pending[db_id]:
                    self._publish(db_id, self._store(db_id))
                self._save(db_id)


def false_fact_candidates(db, n, rng):
    """Plausible but false facts for robustness tests (a faulty agent's proposals):
    'does not exist' claims about real columns, joins between unrelated integer columns,
    and value lists of a real text column with invented values."""
    tables = db.tables()
    cols = {t: db.columns(t) for t in tables}
    ints = [(t, c) for t in tables for c, ty in cols[t] if "INT" in (ty or "").upper()]
    texts = [(t, c) for t in tables for c, ty in cols[t] if "VARCHAR" in (ty or "").upper() or "TEXT" in (ty or "").upper()]
    out = []
    for i in range(n * 5):
        if len(out) >= n:
            break
        kind = ("failure", "join", "values")[i % 3]
        if kind == "failure" and tables:
            t = rng.choice(tables)
            if cols[t]:
                c = rng.choice(cols[t])[0]
                out.append((f"failure:{c.lower()}", "failure", f"no column named '{c}' exists in this database", {c.lower()}))
        elif kind == "join" and len(ints) > 1:
            (ta, ca), (tb, cb) = rng.sample(ints, 2)
            if ta != tb and not (ca.lower().endswith("id") and ca.lower()[:-2] in tb.lower()):
                side = sorted([f"{ta}.{ca}", f"{tb}.{cb}"], key=str.lower)
                cond = f"{side[0]} = {side[1]}"
                out.append((f"join:{cond.lower()}", "join", f"join {cond}", {ca.lower(), cb.lower()}))
        elif kind == "values" and texts:
            t, c = rng.choice(texts)
            fake = [f"{c[:6].upper()}_{rng.randint(100, 999)}" for _ in range(3)]
            out.append((f"values:{t}.{c}".lower(), "values", f"{t}.{c} values: " + ", ".join(fake), {c.lower()}))
    return out[:n]


def inject_false(board, db_id, backend, n, seed=0):
    """Propose n false facts to the board through its normal write path (verification,
    publication policy), as a faulty agent would at the start of the run."""
    import random
    rng = random.Random(f"{seed}:{db_id}")
    board._tl.backend, board._tl.db_id, board._tl.agent = backend, db_id, "injector"
    store = board._store(db_id)
    out = []
    for fid, kind, text, keys in false_fact_candidates(backend, n, rng):
        before = fid in store
        board._put(store, fid, kind, text, keys, qid=-1)
        admitted = (fid in store and not before) or any(f == fid for f, _ in board._pending.get(db_id, []))
        if fid in store and not before:
            store[fid]["injected"] = True
        board._log("inject", db_id=db_id, fid=fid, kind=kind, text=text, admitted=admitted)
        out.append({"fid": fid, "kind": kind, "admitted": admitted})
    return out
