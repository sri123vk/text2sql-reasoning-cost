"""Transactional reasoning memory: the shared fact memory of concurrent agents as a
database-managed object with explicit consistency semantics while the database changes
DURING reasoning (docs/design/txn_memory.md has the full design and the DB analogy).

Pieces (each maps to a classical mechanism):

  VersionCoordinator   one per database. Owns the database versions 0, 1, 2, ... (a version is
                       the state after the first k changes of the change stream), the change
                       log (CDC), and the commit lock that makes "apply change k, maintain the
                       memory, publish version k" one atomic step. Snapshot storage:
                         copy  (default) every version is an immutable DuckDB file; v0 is the
                               original file (opened read-only), v>=1 are copies of a private
                               writable head taken after the change commits. Agents read only
                               immutable files, so reads are consistent whatever the agent's
                               SQL does. Unpinned old versions are deleted (MVCC vacuum).
                         txn   one writable head; each agent question runs inside a DuckDB
                               transaction on its own connection (DuckDB MVCC). Consistent until
                               the first failing statement: DuckDB aborts the transaction on ANY
                               error (binder errors included) and on interrupt (timeouts), and
                               the snapshot cannot be re-acquired. The agent is then moved to
                               the head ("snapshot lost", counted). Kept as a measured
                               alternative; agents make SQL errors on most questions.
  SnapshotBackend      the agent's Backend (what ToolEnv and the memories see). isolation
                       'snapshot': all reads of one question attempt go to the version pinned
                       at its start; 'read_committed': every statement reads the newest version
                       (the unversioned baselines: a live database).
  TxnMemory            MVCC fact store. Each fact version has [begin, end) in database versions
                       (valid time) and a publication sequence number (transaction time). An
                       agent pinned at s reads the versions with begin <= s < end that were
                       published before its question started, so its block is fixed for the
                       question. Writes go to a per-thread staging set (the OCC write set), are
                       verified against the agent's snapshot s, and are published atomically
                       with begin = s. A fact published late (head h > s) is replayed against
                       the change log (s, h]: if a change touched its dependency keys its
                       version ends there (and, under refresh, a catch-up version is computed at
                       h). CDC: the coordinator calls on_version() inside the commit; affected
                       live versions end (invalidate) or get a successor version (refresh);
                       a refresh that yields the same text keeps the version open (no prefix
                       change).
  TxnSession           first mechanism of the agent. Records the version every step executed
                       at; at submit, if the final SQL is to run at the head (submit_at='head')
                       and the head moved, validates the consumed facts (OCC validation):
                       'ignore' (run anyway, measure), 'restart' (abort and re-run the question
                       from scratch on a new snapshot), 'reverify' (tell the agent which facts
                       changed, move it to the head, and let it continue).
  Oracle               ground truth for "fact valid at version v", independent of dependency
                       keys: re-runs the fact's defining query/check on the version. Used for
                       admission verification, stale-read measurement and the invariant check.

Invariant (checked in tests/test_txn_memory.py and logged per question by
scripts/run_concurrent_txn.py): every factual memory item an agent consumed is valid for the
version against which its final SQL executes. It holds by construction for TxnMemory with
submit_at='snapshot' (Theorem R1 lifted to versions: write-time validity at s, CDC ends every
version a change can falsify, under the R1 assumptions of sound dependency keys and complete
announcements) and with submit_at='head' under 'restart'/'reverify' (OCC validation); 'ignore'
and the unversioned baselines violate it and the violations are counted.
"""
import contextlib
import json
import os
import re
import shutil
import tempfile
import threading
import time

from .db import Backend, DuckDBBackend, ExecResult, qident
from .maintained_memory import MaintainedMemory
from .maintained_memory_v5 import (_GROUP_RANK_V5, MaintainedMemoryV5, _split_values, affected_v5,
                                   fact_deps_v5)
from .mechanisms import Mechanism
from .shared_board import SharedBoard, check_fact, false_fact_candidates
from .tools import ToolResult

HEADER = ("\n\nNotes about this database from earlier questions (taken from previous query results; "
          "may be incomplete):\n")


class _NoCache(dict):
    """A key-join cache that never caches: a cached result is only valid for one version."""

    def __contains__(self, k):
        return False

    def __setitem__(self, k, v):
        pass


def _jsonl(path, lock, rec):
    if not path:
        return
    rec = {"t": round(time.time(), 3)} | rec
    with lock:
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, default=str) + "\n")


def _touched(change, granularity="column"):
    touched = {k.lower() for k in change.get("touched", [])}
    if granularity == "table":
        for k in list(touched):
            if k.startswith(("col:", "rows:", "table:")):
                body = k.split(":", 1)[1]
                t = body.rpartition(".")[0] if k.startswith("col:") else body
                touched |= {f"table:{t}", f"rows:{t}"}
    return touched


# ------------------------------------------------------------------------------------------
# database versions
# ------------------------------------------------------------------------------------------
class VersionCoordinator:
    def __init__(self, db_id, src_path, work_dir, mode="copy", threads=None, keep_snapshots=False,
                 log_path=None, log_lock=None):
        if mode not in ("copy", "txn"):
            raise ValueError(f"unknown snapshot mode {mode!r}")
        self.db_id, self.src, self.mode = db_id, src_path, mode
        self.threads, self.keep = threads, keep_snapshots
        self.work = os.path.join(work_dir, db_id)
        os.makedirs(self.work, exist_ok=True)
        self.lock = threading.RLock()      # the commit lock
        self.head = 0
        self.changes = {}                  # version -> change (the CDC log)
        self.handlers = []                 # in-commit handlers: fn(db_id, v, change, backend_at_v)
        self.post_handlers = []            # after-commit handlers (asynchronous announcement)
        self.refs = {0: 0}
        self.paths = {0: src_path}
        self._be = {}
        self.gc_removed = 0
        self.apply_s = []
        self._log_path, self._log_lock = log_path, log_lock or threading.Lock()
        self.head_path = os.path.join(self.work, "head.duckdb")
        shutil.copyfile(src_path, self.head_path)  # the original file is never written
        self.head_be = DuckDBBackend(self.head_path, threads=threads, writable=True)
        self.head_be.tables()

    # -- versions -------------------------------------------------------------------------
    def backend_at(self, v):
        """The (shared, read-only) backend of version v: copy mode any registered version,
        txn mode only the head."""
        with self.lock:
            if self.mode == "txn":
                if v != self.head:
                    raise RuntimeError(f"txn mode keeps only the head (asked for v{v}, head v{self.head})")
                return self.head_be
            if v not in self._be:
                if v not in self.paths:
                    raise RuntimeError(f"{self.db_id} v{v} was vacuumed")
                be = DuckDBBackend(self.paths[v], threads=self.threads)
                for t in be.tables():  # warm the catalog: agents never touch the base connection
                    be.columns(t)
                self._be[v] = be
            return self._be[v]

    def acquire(self, v=None):
        """Pin version v (default: the head) so it is not vacuumed; returns the version."""
        with self.lock:
            v = self.head if v is None else v
            if v not in self.paths and self.mode == "copy":
                raise RuntimeError(f"{self.db_id} v{v} was vacuumed")
            self.refs[v] = self.refs.get(v, 0) + 1
            return v

    def try_acquire(self, v):
        with self.lock:
            if self.mode == "copy" and v not in self.paths:
                return False
            if self.mode == "txn" and v != self.head:
                return False
            self.refs[v] = self.refs.get(v, 0) + 1
            return True

    def release(self, v):
        with self.lock:
            self.refs[v] = self.refs.get(v, 1) - 1
            self._vacuum(v)

    def _vacuum(self, v):
        if self.mode != "copy" or self.keep or v == self.head or self.refs.get(v, 0) > 0 or v == 0:
            return  # v0 is the original file: never deleted
        be = self._be.pop(v, None)
        if be is not None:
            be.con.close()
        p = self.paths.pop(v, None)
        if p and os.path.exists(p):
            try:
                os.remove(p)
                self.gc_removed += 1
            except OSError:
                pass

    def gold_at(self, qid, v, default):
        """Gold SQL of question qid at version v: the latest override among changes 1..v."""
        gold = default
        for u in range(1, v + 1):
            ch = self.changes.get(u)
            if ch:
                g = (ch.get("gold_overrides") or {}).get(str(qid))
                if g:
                    gold = g
        return gold

    # -- the change applier's commit ----------------------------------------------------------
    def apply(self, change):
        """Apply one change to the head and publish it as version head+1 (atomically with the
        in-commit handlers: no agent can pin v+1 before the memory has been maintained)."""
        sqls = change["sql"] if isinstance(change["sql"], list) else [change["sql"]]
        t0 = time.perf_counter()
        if self.mode == "txn":
            with self.lock:
                self._exec_change(sqls)
                v = self.head + 1
                self.changes[v] = change
                self.refs.setdefault(v, 0)
                self.head = v  # the head connection already shows v; handlers run inside the lock
                for h in self.handlers:
                    h(self.db_id, v, change, self.head_be)
        else:
            self._exec_change(sqls)
            # an open DuckDB file cannot be copied on Windows, and a closed one is checkpointed
            self.head_be.con.close()
            with self.lock:
                v = self.head + 1
            path = os.path.join(self.work, f"v{v}.duckdb")
            shutil.copyfile(self.head_path, path)
            self.head_be = DuckDBBackend(self.head_path, threads=self.threads, writable=True)
            with self.lock:
                self.paths[v] = path
                self.changes[v] = change
                self.refs.setdefault(v, 0)
                be_v = self.backend_at(v)
                for h in self.handlers:
                    h(self.db_id, v, change, be_v)
                old, self.head = self.head, v
                self._vacuum(old)
        dt = time.perf_counter() - t0
        self.apply_s.append(dt)
        _jsonl(self._log_path, self._log_lock, {"ev": "change", "db_id": self.db_id, "version": v,
                                                "change_id": change.get("id"), "kind": change.get("kind"),
                                                "touched": change.get("touched"), "apply_s": round(dt, 4)})
        for h in self.post_handlers:  # asynchronous announcement (the maintained-memory baseline)
            h(self.db_id, v, change, self)
        return v

    def _exec_change(self, sqls):
        con = self.head_be.con
        con.execute("BEGIN TRANSACTION")
        try:
            for q in sqls:
                con.execute(q)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        self.head_be._tables, self.head_be._cols = None, {}

    def close(self):
        with self.lock:
            for be in self._be.values():
                try:
                    be.con.close()
                except Exception:  # noqa: BLE001
                    pass
            self._be.clear()
            try:
                self.head_be.con.close()
            except Exception:  # noqa: BLE001
                pass


class SnapshotBackend(Backend):
    """One agent's view of the database (used by its ToolEnv and by the memories)."""
    engine = "duckdb"
    dialect = "DuckDB"

    def __init__(self, coord, isolation="snapshot", name=None):
        if isolation not in ("snapshot", "read_committed"):
            raise ValueError(f"unknown isolation {isolation!r}")
        if coord.mode == "txn" and isolation != "snapshot":
            raise ValueError("snapshot mode 'txn' supports isolation 'snapshot' only")
        self.coord, self.isolation, self.name = coord, isolation, name
        self.version = None          # the version reads go to
        self.last_exec_version = None
        self.lost = 0                # txn mode: snapshots lost to aborted transactions
        self._hold = 0
        self._cur = None
        self._cat = None

    # -- pinning ------------------------------------------------------------------------------
    def begin(self):
        """Start of a question attempt: pin the head (both isolations)."""
        self.move_to(None)
        return self.version

    def move_to(self, v=None):
        """Pin version v (default the head) and release the previous pin."""
        c = self.coord
        if c.mode == "txn":
            with c.lock:  # BEGIN + first catalog read inside the commit lock: the snapshot is exactly head
                if v is not None and v != c.head:
                    raise RuntimeError("txn mode can only move to the head")
                if self._cur is not None:
                    try:
                        self._cur.execute("ROLLBACK")
                    except Exception:  # noqa: BLE001
                        pass
                    self._cur.close()
                self._cur = c.head_be.con.cursor()
                self._cur.execute("BEGIN TRANSACTION")
                # DuckDB starts a transaction lazily: SELECT 1 does not fix the snapshot, a catalog
                # read does (tested in tests/test_txn_memory.py)
                self._cur.execute("SELECT count(*) FROM duckdb_tables()").fetchall()
                old, self.version = self.version, c.head
                self._cat = None
            return self.version
        new = c.acquire(v)
        old, self.version = self.version, new
        if old is not None:
            c.release(old)
        return new

    def release(self):
        if self.coord.mode == "txn":
            if self._cur is not None:
                try:
                    self._cur.execute("ROLLBACK")
                except Exception:  # noqa: BLE001
                    pass
                self._cur.close()
                self._cur = None
        elif self.version is not None:
            self.coord.release(self.version)
        self.version = None

    def _advance(self):
        if self.isolation == "read_committed" and not self._hold and self.version != self.coord.head:
            self.move_to(None)

    @contextlib.contextmanager
    def hold(self, advance=True):
        """Keep the current version for a group of reads (a fact check); yields the version.
        advance=False keeps the version as it is (read_committed: no move to the head first)."""
        if advance:
            self._advance()
        self._hold += 1
        try:
            yield self.version
        finally:
            self._hold -= 1

    # -- Backend ---------------------------------------------------------------------------------
    def tables(self):
        self._advance()
        if self.coord.mode == "copy":
            return self.coord.backend_at(self.version).tables()
        self._catalog()
        return list(self._cat)

    def columns(self, table):
        self._advance()
        if self.coord.mode == "copy":
            return self.coord.backend_at(self.version).columns(table)
        self._catalog()
        return self._cat.get(table, [])

    def _catalog(self):
        if self._cat is None:
            cat = {}
            try:
                rows = self._cur.execute(
                    "SELECT table_name, column_name, data_type FROM information_schema.columns "
                    "WHERE table_schema='main' ORDER BY table_name, ordinal_position").fetchall()
            except Exception:  # noqa: BLE001 - aborted transaction
                self._recover()
                return self._catalog()
            for t, c, ty in rows:
                cat.setdefault(t, []).append((c, ty))
            self._cat = dict(sorted(cat.items()))
        return self._cat

    def execute(self, sql, max_rows=None, timeout_s=30.0):
        self._advance()
        if self.coord.mode == "copy":
            res = self.coord.backend_at(self.version).execute(sql, max_rows=max_rows, timeout_s=timeout_s)
            self.last_exec_version = self.version
            return res
        bad = self.coord.head_be._read_only_violation(sql)
        if bad:
            return ExecResult(error=bad)
        cur = self._cur
        timer = threading.Timer(timeout_s, cur.interrupt)
        t0 = time.perf_counter()
        timer.start()
        try:
            cur.execute(sql)
            cols, rows, trunc = self._fetch(cur, max_rows)
            self.last_exec_version = self.version
            return ExecResult(cols, rows, None, trunc, time.perf_counter() - t0)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if "INTERRUPT" in msg.upper():
                msg = f"Query timed out after {timeout_s:.0f}s"
            return ExecResult(error=msg, latency_s=time.perf_counter() - t0)
        finally:
            timer.cancel()
            self._check_aborted()

    def _check_aborted(self):
        try:
            self._cur.execute("SELECT 1").fetchall()
        except Exception:  # noqa: BLE001
            self._recover()

    def _recover(self):
        """txn mode: DuckDB aborted the transaction (any error aborts it); the old snapshot is
        gone, so the agent continues on the head."""
        self.lost += 1
        self.move_to(None)


# ------------------------------------------------------------------------------------------
# ground truth
# ------------------------------------------------------------------------------------------
class Oracle:
    """Is a fact valid on a backend (one version)? flavor 'v5': rich schema facts and key joins
    (maintained_memory_v5, TxnMemory); 'plain': plain schema facts and 'join returns a row'
    (SharedBoard / DBMemory)."""

    def __init__(self, flavor="v5", strict_joins=True, complete_lists=False):
        # complete_lists=False: a values fact claims only that its listed values exist. DBMemory
        # writes a list without ' ...' whenever the probe returned fewer than max_values rows and
        # was not truncated, which includes probes with their own LIMIT (e.g. LIMIT 10 on a
        # 600-value column), so "no ' ...'" does not reliably mean "complete" (BIRD mock run:
        # 29 of 29 rejections at admission were such lists). True also checks completeness.
        self.flavor, self.strict_joins, self.complete_lists = flavor, strict_joins, complete_lists
        d = tempfile.mkdtemp(prefix="rr_oracle_")
        lp = os.path.join(d, "log.jsonl")
        self._v5 = MaintainedMemoryV5(d, lp, policy="refresh")
        self._plain = MaintainedMemory(d, lp, policy="refresh")
        self._v5._join_cache = _NoCache()

    def valid(self, fid, fact, db):
        kind, text = fact["kind"], fact["text"]
        try:
            if kind == "echo":
                return True  # not a factual item
            if kind == "values":
                return self._values_valid(text, db, self.complete_lists)
            if kind == "join":
                ok, _ = check_fact("join", text, db)
                if ok and (self.flavor == "v5" or self.strict_joins):
                    cond = text[5:] if text.startswith("join ") else text
                    ok = self._v5._key_join(cond, db)
                return bool(ok)
            if kind == "failure":
                return bool(check_fact("failure", text, db)[0])
            if kind == "schema":
                mem = self._v5 if self.flavor == "v5" else self._plain
                return mem._recompute(fid, fact, db) == text
            if kind in ("tables", "loc"):
                return self._v5._recompute(fid, fact, db) == text
        except Exception:  # noqa: BLE001 - a fact whose check fails is not valid
            return False
        return True

    @staticmethod
    def _values_valid(text, db, complete_lists=False):
        """Every listed value occurs in the column; with complete_lists, a list without ' ...' must
        also be the whole distinct set. Order is not part of the fact (probes are often unordered).
        The list is split on ', ', so a value that itself contains ', ' ('Cho-Manno, Revolutionary'
        in card_games) arrives as several tokens: the tokens must be segmentable into existing
        values, merging up to 3 adjacent tokens (exact, where maintained_memory_v5's delta check
        conservatively fails)."""
        head, toks, more = _split_values(text)
        t_txt, _, c_txt = head.rpartition(".")
        t = db.resolve_table(t_txt)
        col = t and next((c for c, _ in db.columns(t) if c.lower() == c_txt.lower()), None)
        if not col:
            return False

        def wild(x):  # NULL and cells cut at 80 characters cannot be checked by equality
            return x in ("NULL", "None") or x.endswith("...")

        n = len(toks)
        cands = sorted({", ".join(toks[i:j]) for i in range(n) for j in range(i + 1, min(n, i + 3) + 1)
                        if not (j == i + 1 and wild(toks[i]))})
        cv = f"CAST({qident(col)} AS VARCHAR)"
        found = set()
        for k in range(0, len(cands), 200):
            lits = ", ".join("'" + v.replace("'", "''") + "'" for v in cands[k:k + 200])
            r = db.execute(f"SELECT DISTINCT {cv} FROM {qident(t)} WHERE {cv} IN ({lits})", timeout_s=10)
            if r.error:
                return False
            found |= {row[0] for row in r.rows}
        best = [None] * (n + 1)  # fewest values the first i tokens can be segmented into
        best[0] = 0
        for i in range(n):
            if best[i] is None:
                continue
            for L in (1, 2, 3):
                if i + L > n:
                    break
                seg = ", ".join(toks[i:i + L])
                if (L == 1 and wild(toks[i])) or seg in found:
                    if best[i + L] is None or best[i] + 1 < best[i + L]:
                        best[i + L] = best[i] + 1
        if best[n] is None:
            return False
        if complete_lists and not more and not any(wild(x) for x in toks):
            r = db.execute(f"SELECT COUNT(DISTINCT {qident(col)}) FROM {qident(t)}", max_rows=1, timeout_s=10)
            return not r.error and bool(r.rows) and r.rows[0][0] == best[n]
        return True


# ------------------------------------------------------------------------------------------
# the MVCC fact store
# ------------------------------------------------------------------------------------------
class TxnMemory(MaintainedMemoryV5):
    """policy: refresh | invalidate | flush | none (none = versioned store without CDC, the
    negative control: versions never end). See the module docstring."""
    name = "txn_memory"

    def __init__(self, store_dir, log_path, policy="refresh", verify=True, extend_back=False, **kw):
        super().__init__(store_dir, log_path, policy=policy, **kw)
        self.verify, self.extend_back = verify, extend_back
        self._join_cache = _NoCache()
        self._coords = {}
        self._mvs = {}
        self._tl = threading.local()
        self._oracle = Oracle("v5")
        self._oracle._v5.rich = self.rich
        self.stats = {"staged": 0, "published": 0, "dup": 0, "rejected": 0, "late_ended": 0,
                      "catchup": 0, "ended": 0, "refreshed": 0, "unchanged": 0, "spared": 0}
        self._stat_lock = threading.Lock()

    def _bump(self, k, n=1):
        with self._stat_lock:
            self.stats[k] = self.stats.get(k, 0) + n

    # -- wiring ----------------------------------------------------------------------------------
    def attach(self, coord):
        self._coords[coord.db_id] = coord
        coord.handlers.append(self.on_version)

    def _mv(self, db_id):
        with self._lock:
            return self._mvs.setdefault(db_id, {"vers": [], "by_fid": {}, "slot": {}, "seq": 0})

    # the parents' write path (DBMemory/DBMemoryV5/MaintainedMemoryV5.observe_step -> _put) writes
    # into this per-thread staging dict: the question's private write set
    def _store(self, db_id):
        st = getattr(self._tl, "stage", None)
        if st is None:
            st = self._tl.stage = {}
        return st.setdefault(db_id, {})

    def _save(self, db_id):
        return  # saved once at the end (flush): an MVCC dump per question would serialize agents

    def flush(self):
        for db_id, mv in list(self._mvs.items()):
            with open(self._path(self.store_dir, db_id), "w", encoding="utf-8", newline="\n") as f:
                json.dump(mv["vers"], f, indent=1, default=str)

    # -- visibility --------------------------------------------------------------------------------
    @staticmethod
    def _covers(fv, v):
        return fv["begin"] <= v and (fv["end"] is None or v < fv["end"])

    def visible(self, db_id, v, max_seq=None):
        coord = self._coords[db_id]
        mv = self._mv(db_id)
        with coord.lock:
            return [dict(fv) for fv in mv["vers"] if self._covers(fv, v) and (max_seq is None or fv["seq"] <= max_seq)]

    def version_at(self, db_id, fid, v):
        coord = self._coords[db_id]
        mv = self._mv(db_id)
        with coord.lock:
            for i in mv["by_fid"].get(fid, []):
                fv = mv["vers"][i]
                if self._covers(fv, v):
                    return dict(fv)
        return None

    def invalid_at(self, db_id, consumed, v):
        """Key-based (CDC) stale detection: consumed versions that ended at or before v."""
        coord = self._coords[db_id]
        mv = self._mv(db_id)
        out = []
        with coord.lock:
            for c in consumed:
                vid = c.get("vid")
                if vid is None:
                    continue
                fv = mv["vers"][vid]
                if fv["end"] is not None and fv["end"] <= v:
                    out.append(c)
        return out

    def _ordered(self, vis):
        if self.layout == "grouped":
            return sorted(vis, key=lambda fv: (_GROUP_RANK_V5.get(fv["kind"], 9), fv["slot"]))
        return sorted(vis, key=lambda fv: fv["slot"])

    def task_context(self, task, state):
        db_id = task["db_id"]
        be = state["backend"]
        if be.version is None:
            be.begin()
        v = be.version
        mv = self._mv(db_id)
        with self._coords[db_id].lock:
            seq = mv["seq"]
            vis = [fv for fv in mv["vers"] if self._covers(fv, v)]
        lines, used, chosen, consumed = [], 0, [], []
        for fv in self._ordered(vis):
            if fv["kind"] == "echo":
                continue
            t = "- " + fv["text"]
            if used + len(t) <= self.budget_chars:
                lines.append(t)
                used += len(t)
                chosen.append(fv["fid"])
                consumed.append({"fid": fv["fid"], "vid": fv["vid"], "kind": fv["kind"], "text": fv["text"],
                                 "begin": fv["begin"], "end_at_read": fv["end"]})
        state["txn_consumed"] = consumed
        state["txn_read"] = {"version": v, "seq": seq}
        if not lines:
            state.pop("memory_prefix", None)
            return "", []
        state["memory_prefix"] = HEADER + "\n".join(lines)
        return "", chosen

    # -- writes: stage -> verify at the snapshot -> publish ------------------------------------------
    def observe_step(self, task, step, state):
        super().observe_step(task, step, state)
        self._publish_stage(task, state)

    def _publish_stage(self, task, state):
        st = getattr(self._tl, "stage", None) or {}
        stage = st.pop(task["db_id"], None)
        if not stage:
            return
        be = state["backend"]
        with be.hold() as v:
            for fid, fact in stage.items():
                self._bump("staged")
                ok = (not self.verify) or self._oracle.valid(fid, fact, be)
                if not ok:
                    self._bump("rejected")
                    self._log({"ev": "reject", "db_id": task["db_id"], "fid": fid, "kind": fact["kind"],
                               "text": fact["text"], "version": v, "qid": task["question_id"]})
                    continue
                self.publish(task["db_id"], fid, fact, v, origin="admit", qid=task["question_id"],
                             agent=state.get("agent_id"))

    def publish(self, db_id, fid, fact, v, origin="admit", qid=None, agent=None):
        """Publish a fact verified at version v. Returns the new version record or None (dup)."""
        coord = self._coords[db_id]
        mv = self._mv(db_id)
        deps = fact_deps_v5(fid, fact, self.rich)
        with coord.lock:
            h = coord.head
            existing = [mv["vers"][i] for i in mv["by_fid"].get(fid, [])]
            for fv in existing:
                if self._covers(fv, v):
                    fv["hits_written"] = fv.get("hits_written", 1) + 1
                    self._bump("dup")
                    return None

            def hits(u):
                if self.policy == "none":
                    return False
                if self.policy == "flush":
                    return True
                return affected_v5(deps, _touched(coord.changes[u], self.granularity))

            end = next((u for u in range(v + 1, h + 1) if hits(u)), None)
            begin = v
            if self.extend_back and self.policy != "none":
                begin = next((u for u in range(v, 0, -1) if hits(u)), 0)
            for fv in existing:  # versions of one fact never overlap
                if fv["end"] is not None and fv["end"] <= v:
                    begin = max(begin, fv["end"])
                if fv["begin"] > v:
                    end = fv["begin"] if end is None else min(end, fv["begin"])
            rec = self._add(mv, fid, fact, begin, end, origin, qid, agent, verified_at=v)
            self._log({"ev": "publish", "db_id": db_id, "fid": fid, "vid": rec["vid"], "begin": begin,
                       "end": end, "verified_at": v, "head": h, "origin": origin, "qid": qid, "agent": agent})
            self._bump("published")
            if end is not None and end <= h:
                self._bump("late_ended")
                if self.policy == "refresh" and not any(self._covers(mv["vers"][i], h) for i in mv["by_fid"][fid]):
                    new = self._recompute(fid, rec, coord.backend_at(h))
                    if new is not None:
                        nr = self._add(mv, fid, dict(rec, text=new), h, None, "catchup", qid, agent, verified_at=h)
                        self._bump("catchup")
                        self._log({"ev": "catchup", "db_id": db_id, "fid": fid, "vid": nr["vid"], "begin": h})
            return rec

    def _add(self, mv, fid, fact, begin, end, origin, qid, agent, verified_at):
        mv["seq"] += 1
        slot = mv["slot"].setdefault(fid, mv["seq"])
        rec = {"vid": len(mv["vers"]), "fid": fid, "kind": fact["kind"], "text": fact["text"],
               "keys": sorted(fact.get("keys", [])), "begin": begin, "end": end, "seq": mv["seq"], "slot": slot,
               "origin": origin, "source_qid": qid, "agent": agent, "verified_at": verified_at, "hits_written": 1}
        mv["vers"].append(rec)
        mv["by_fid"].setdefault(fid, []).append(rec["vid"])
        return rec

    # -- CDC: called by the coordinator inside the commit of version v ------------------------------
    def on_version(self, db_id, v, change, db):
        t0 = time.perf_counter()
        mv = self._mv(db_id)
        touched = _touched(change, self.granularity)
        live = [fv for fv in mv["vers"] if fv["end"] is None and fv["begin"] < v]
        ended, refreshed, unchanged, spared, affected_n = [], [], [], [], 0
        for fv in live:
            fid = fv["fid"]
            if self.policy == "flush":
                hit = True
            else:
                hit = affected_v5(fact_deps_v5(fid, fv, self.rich), touched)
            if not hit:
                continue
            affected_n += 1
            if self.policy == "none":
                continue
            if self.policy in ("invalidate", "refresh") and self._delta_spared(fid, fv, change, db):
                spared.append(fid)
                continue
            if self.policy in ("invalidate", "flush"):
                fv["end"] = v
                ended.append(fid)
                continue
            new = self._recompute(fid, fv, db)
            if new is None:
                fv["end"] = v
                ended.append(fid)
            elif self._same(fv, new):
                unchanged.append(fid)  # the version stays open: no prefix change
            else:
                fv["end"] = v
                self._add(mv, fid, dict(fv, text=new), v, None, "refresh", fv.get("source_qid"), "cdc", v)
                refreshed.append(fid)
        self._bump("ended", len(ended))
        self._bump("refreshed", len(refreshed))
        self._bump("unchanged", len(unchanged))
        self._bump("spared", len(spared))
        self._log({"ev": "cdc", "db_id": db_id, "version": v, "change_id": change.get("id"), "policy": self.policy,
                   "touched": sorted(touched), "n_live": len(live), "n_affected": affected_n,
                   "n_ended": len(ended), "n_refreshed": len(refreshed), "n_unchanged": len(unchanged),
                   "n_spared": len(spared), "maint_s": round(time.perf_counter() - t0, 5),
                   "ended": ended, "refreshed": refreshed})

    def on_change(self, db_id, change, backend):
        return  # versions come through on_version (the coordinator's commit), not between questions

    # -- robustness: false facts through the normal write path -------------------------------------
    def inject(self, db_id, backend, n, seed=0):
        import random
        rng = random.Random(f"{seed}:{db_id}")
        out = []
        with backend.hold() as v:
            for fid, kind, text, keys in false_fact_candidates(backend, n, rng):
                fact = {"kind": kind, "text": text, "keys": sorted(keys)}
                ok = (not self.verify) or self._oracle.valid(fid, fact, backend)
                rec = self.publish(db_id, fid, fact, v, origin="inject", qid=-1, agent="injector") if ok else None
                out.append({"fid": fid, "kind": kind, "admitted": rec is not None})
        return out


# ------------------------------------------------------------------------------------------
# baselines: record what was consumed (and make maintained memory thread-safe)
# ------------------------------------------------------------------------------------------
class _RecordConsumed:
    def _consumed(self, db_id, chosen):
        store = self._stores.get(db_id) or {}
        out = []
        for fid in chosen:
            f = store.get(fid)
            if f and f["kind"] != "echo":
                out.append({"fid": fid, "vid": None, "kind": f["kind"], "text": f["text"]})
        return out


class RecordingBoard(_RecordConsumed, SharedBoard):
    """The current shared board (no versioning, no invalidation), recording consumed facts."""

    def task_context(self, task, state):
        with self._board_lock:
            notes, chosen = super().task_context(task, state)
            state["txn_consumed"] = self._consumed(task["db_id"], chosen)
        return notes, chosen


class RecordingMaintained(_RecordConsumed, MaintainedMemoryV5):
    """maintained_memory_v5 shared by concurrent agents, maintained when a change is announced
    (after the commit, asynchronously) and read by an agent only at its next question."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._mlock = threading.RLock()

    def task_context(self, task, state):
        with self._mlock:
            notes, chosen = super().task_context(task, state)
            state["txn_consumed"] = self._consumed(task["db_id"], chosen)
        return notes, chosen

    def observe_step(self, task, step, state):
        with self._mlock:
            super().observe_step(task, step, state)

    def task_end(self, task, record, state):
        with self._mlock:
            super().task_end(task, record, state)

    def on_change(self, db_id, change, backend):
        with self._mlock:
            super().on_change(db_id, change, backend)

    def announce(self, db_id, v, change, coord):
        """post-commit handler: maintain on the new version (pinned for the duration)."""
        if coord.try_acquire(v):
            try:
                self.on_change(db_id, change, coord.backend_at(v))
            finally:
                coord.release(v)


# ------------------------------------------------------------------------------------------
# the agent's transaction: snapshot bookkeeping and submit-time validation
# ------------------------------------------------------------------------------------------
class RestartQuestion(Exception):
    def __init__(self, info):
        super().__init__("restart")
        self.info = info


_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def lineage(consumed, sql):
    """Facts whose table, column, join or value literal occurs in the SQL (theory R4, L(sql))."""
    if not sql:
        return []
    low = sql.lower()
    words = set(_WORD.findall(low))
    lits = {m.lower() for m in re.findall(r"'((?:[^']|'')*)'", sql)}
    out = []
    for c in consumed:
        k, text, fid = c["kind"], c["text"], c["fid"]
        body = fid.split(":", 1)[1] if ":" in fid else ""
        if k == "tables":
            out.append(c)
        elif k == "schema":
            if body.lower().strip('"') in words or f'"{body.lower()}"' in low:
                out.append(c)
        elif k == "values":
            _, col = body.rsplit(".", 1) if "." in body else ("", body)
            _, vals, _ = _split_values(text)
            if col in words and any(v.lower() in lits for v in vals):
                out.append(c)
        elif k == "join":
            sides = [s.rpartition(".")[2].strip().strip('"') for s in body.split(" = ")]
            if sides and all(s in words for s in sides):
                out.append(c)
        elif k in ("failure", "loc"):
            if body in words:
                out.append(c)
    return out


class TxnSession(Mechanism):
    """Put FIRST in the mechanism list (outermost wrap_tool). See the module docstring."""
    name = "txn_session"

    def __init__(self, submit_at="snapshot", stale_policy="ignore", scope="injected", validate="keys",
                 max_restarts=2, memory=None, oracle=None, log_path=None, log_lock=None):
        assert submit_at in ("snapshot", "head") and stale_policy in ("ignore", "restart", "reverify")
        assert scope in ("injected", "used") and validate in ("keys", "oracle")
        self.submit_at, self.policy, self.scope, self.validate = submit_at, stale_policy, scope, validate
        self.max_restarts, self.memory, self.oracle = max_restarts, memory, oracle
        self._log_path, self._log_lock = log_path, log_lock or threading.Lock()

    def task_context(self, task, state):
        be = state["backend"]
        if be.version is None:
            be.begin()
        state["txn"] = {"snapshot": be.version, "attempt": task.get("_txn_attempt", 0), "reverifies": 0,
                        "validations": [], "retracted": [], "lost0": be.lost}
        return "", []

    def observe_step(self, task, step, state):
        if step["action"] in ("run_sql", "submit", "describe_table", "list_tables"):
            step["db_version"] = state["backend"].last_exec_version if step["action"] in ("run_sql", "submit") \
                else state["backend"].version

    def _detect(self, task, cands, h, be):
        if self.validate == "keys" and isinstance(self.memory, TxnMemory):
            return self.memory.invalid_at(task["db_id"], cands, h)
        return [c for c in cands if not self.oracle.valid(c["fid"], c, be)]

    def wrap_tool(self, action, arg, call_next, task, state):
        be = state["backend"]
        tx = state["txn"]
        if action != "submit" or self.submit_at != "head" or be.isolation != "snapshot":
            return call_next(action, arg)
        s, h = be.version, be.coord.head
        if h == s:
            return call_next(action, arg)
        be.move_to(None)  # the final SQL will run at the head
        h = be.version
        consumed = state.get("txn_consumed", [])
        cands = consumed if self.scope == "injected" else lineage(consumed, arg)
        stale = self._detect(task, cands, h, be)
        ev = {"from": s, "to": h, "n_checked": len(cands), "n_stale": len(stale),
              "stale": [c["fid"] for c in stale], "action": "accept"}
        tx["validations"].append(ev)
        if stale and self.policy == "restart" and tx["attempt"] < self.max_restarts:
            ev["action"] = "restart"
            self._log(task, ev)
            steps = state["steps"]
            raise RestartQuestion({"from": s, "to": h, "stale": ev["stale"], "n_steps": len(steps),
                                   "llm_s": sum(st["llm"]["latency_s"] for st in steps),
                                   "prompt_tokens": sum(st["llm"]["prompt_tokens"] or 0 for st in steps),
                                   "cached_tokens": sum(st["llm"]["cached_tokens"] or 0 for st in steps)})
        if stale and self.policy == "reverify" and tx["reverifies"] < self.max_restarts:
            ev["action"] = "reverify"
            tx["reverifies"] += 1
            # keep the set read at s: a fallback answer (last good run_sql) may still come from s
            tx.setdefault("consumed_history", []).append({"version": s, "consumed": consumed})
            lines, keep = [], {c["vid"] if c.get("vid") is not None else c["fid"] for c in stale}
            new_consumed = [c for c in consumed if (c["vid"] if c.get("vid") is not None else c["fid"]) not in keep]
            for c in stale:
                now = None
                if isinstance(self.memory, TxnMemory):
                    fv = self.memory.version_at(task["db_id"], c["fid"], h)
                    if fv:
                        now = fv["text"]
                        new_consumed.append({"fid": fv["fid"], "vid": fv["vid"], "kind": fv["kind"],
                                             "text": fv["text"], "begin": fv["begin"], "end_at_read": fv["end"]})
                lines.append(f"- was: {c['text']}\n  now: {now if now else 'no longer true'}")
                tx["retracted"].append(c["fid"])
            state["txn_consumed"] = new_consumed
            self._log(task, ev)
            return ToolResult("The database changed while you were working, so your submission was not run. "
                              "These notes from the start of the question are out of date:\n" + "\n".join(lines) +
                              "\nCheck your query against the current data and submit again.",
                              error=True, served_by="txn_reverify")
        if stale:
            ev["action"] = "accept_stale"
        self._log(task, ev)
        return call_next(action, arg)

    def _log(self, task, ev):
        _jsonl(self._log_path, self._log_lock, {"ev": "validate", "db_id": task["db_id"],
                                                "qid": task["question_id"]} | ev)

    def task_end(self, task, record, state):
        tx = state.get("txn", {})
        be = state["backend"]
        record["txn"] = {"snapshot": tx.get("snapshot"), "version_at_end": be.version,
                         "head_at_end": be.coord.head, "attempt": tx.get("attempt", 0),
                         "reverifies": tx.get("reverifies", 0), "validations": tx.get("validations", []),
                         "retracted": tx.get("retracted", []), "consumed": state.get("txn_consumed", []),
                         "consumed_history": tx.get("consumed_history", []),
                         "snapshots_lost": be.lost - tx.get("lost0", be.lost)}


def consumed_for(record, version):
    """The consumed set the agent held while on `version` (reverify replaces it when it moves)."""
    tx = record.get("txn", {})
    if version is not None and version != tx.get("version_at_end"):
        for h in reversed(tx.get("consumed_history", [])):
            if h["version"] == version:
                return h["consumed"]
    return tx.get("consumed", [])


def exec_version(record):
    """Version the final SQL executed at: the submit step, else the step of the fallback run_sql."""
    pred = record.get("pred_sql")
    for st in reversed(record.get("steps", [])):
        if st["action"] in ("submit", "run_sql") and not st["tool"]["error"] and st.get("arg") == pred:
            return st.get("db_version")
    return None


__all__ = ["VersionCoordinator", "SnapshotBackend", "Oracle", "TxnMemory", "RecordingBoard",
           "RecordingMaintained", "TxnSession", "RestartQuestion", "lineage", "exec_version", "consumed_for", "HEADER"]
