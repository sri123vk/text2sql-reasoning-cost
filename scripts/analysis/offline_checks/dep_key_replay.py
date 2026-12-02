#!/usr/bin/env python3
"""Offline check 2 (and the data for check 5): replay the evo runs' memory stores against the
change stream and judge every (change, stored fact) pair under several dependency-key rules.

theory.md R1, Corollary 1a and validation (a). For each v4 evo run we rebuild the per-database
memory store exactly as the run did: the recorded agent steps are fed to MaintainedMemory's
observe_step (v4 defining queries: the values refresh query has no ORDER BY), and the 96 changes
of bird_meta/changes_v1.json are applied to a copy of the DuckDB database between questions, as
scripts/run_agent.py did. The rebuilt maintenance log is compared with the run's own
maintain_log.jsonl (facts before / affected / refreshed / dropped per change) and the rebuilt
memory block with the recorded memory_prefix, so the fidelity of the replay is measured.

At every change, for every fact in the store (affected or not), we evaluate the fact on the
database just before and just after the change:
  validity   the fact's claim (as in scripts/analysis/evo_safety.py: listed values exist, list
             complete, table/column lists, join returns a row, 'no column X' still true)
  exact      the deterministic (ORDER BY) defining-query output (values) or the truth itself
A pair is *necessary* to maintain if validity (or exact output) changed.

Rules (a fact is flagged = it would be invalidated / refreshed):
  table        coarse: any change to table t flags every fact on t (--maintain-granularity table)
  column       deployed: rr/maintained_memory.affected over column/table/rows/catalog keys
  polarity     column, but row deletes do not flag anti-monotone facts (failure / uniqueness)
  fine         predicate/value-level:
                 rename t.a -> b   flags schema:t, values:t.a, joins on t.a, failure:'b'
                 recode t.c (old values O)   flags values:t.c iff a listed value is in O (or a
                                   listed value is truncated/NULL); joins on t.c (conservative)
                 delete from t where P   counting delta, computed BEFORE the delete:
                                   values on t flagged iff some listed value has no row left
                                   outside P; joins on t flagged iff no joined row survives
  oracle       necessary (validity)
Soundness: a rule misses a pair if the pair is necessary but not flagged (must be 0).

Run on v4/evo_refresh (refresh), v4/evo_invalidate (invalidate) and v4/evo_stale (none).
For evo_stale it also writes the per-fact falsification events and the facts shown per question,
the input of staleness_sim.py (check 5).

  python scripts/analysis/offline_checks/dep_key_replay.py [--db-dir ../bird_duckdb/duckdb]
      [--work-dir <scratch>] [--runs evo_refresh,evo_invalidate,evo_stale]
Outputs: results/analysis/offline_checks/dep_pairs_<run>.csv.gz, dep_key_replay.json,
         stale_events_evo_stale.json
"""
import argparse
import csv
import gzip
import json
import os
import re
import shutil
import sys
import tempfile
from collections import defaultdict

import oc_common as C
from rr.db import qident
from rr.maintained_memory import MaintainedMemory, affected, fact_deps
from rr.tools import _cell

RUNS = {"evo_refresh": "refresh", "evo_invalidate": "invalidate", "evo_stale": "none"}
RULES = ("table", "column", "polarity", "fine")


class V4MaintainedMemory(MaintainedMemory):
    """MaintainedMemory with the v4 values refresh query (no ORDER BY) and an in-memory log."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.records = []

    def _recompute(self, fid, fact, db):
        if fact["kind"] != "values":
            return super()._recompute(fid, fact, db)
        head = fact["text"].partition(" values: ")[0]
        t_txt, _, c_txt = head.rpartition(".")
        t = db.resolve_table(t_txt)
        if not t:
            return None
        col = next((c for c, _ in db.columns(t) if c.lower() == c_txt.lower()), None)
        if col is None:
            return None
        r = db.execute(f"SELECT DISTINCT {qident(col)} FROM {qident(t)} LIMIT {self.max_values + 1}",
                       max_rows=self.max_values + 1, timeout_s=60)
        if r.error or not r.rows:
            return None
        vals = [_cell(row[0], 80) for row in r.rows[: self.max_values]]
        more = " ..." if len(r.rows) > self.max_values else ""
        return f"{head} values: " + ", ".join(vals) + more

    def _log(self, rec):
        self.records.append(rec)

    def _save(self, db_id):
        pass


# ------------------------------------------------------------------ fact parsing / truth
def unq(s):
    s = s.strip()
    return s[1:-1] if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"`" else s


def split_values(text):
    head, _, rest = text.partition(" values: ")
    more = rest.endswith(" ...")
    vals = [v.strip() for v in (rest[:-4] if more else rest).split(", ") if v.strip()]
    return head, vals, more


def resolve_tc(db, head):
    t_txt, _, c_txt = head.rpartition(".")
    t = db.resolve_table(unq(t_txt))
    if not t:
        return None, None
    return t, next((c for c, _ in db.columns(t) if c.lower() == unq(c_txt).lower()), None)


def lit(v):
    return "'" + v.replace("'", "''") + "'"


def truth(kind, text, db):
    """(validity truth, exact output); same validity semantics as evo_safety.truth."""
    from rr.shared_board import check_fact
    if kind == "tables":
        v = ["T", sorted(t.lower() for t in db.tables())]
        return v, v
    if kind == "schema":
        t = db.resolve_table(unq(text.split("(", 1)[0]))
        v = ["S", None if not t else [[c.lower(), ty] for c, ty in db.columns(t)]]
        return v, v
    if kind == "values":
        head, vals, more = split_values(text)
        t, col = resolve_tc(db, head)
        if not t or not col:
            return ["V", None], None
        chk = sorted({v for v in vals if v not in ("NULL", "None") and not v.endswith("...")})
        exists = []
        if chk:
            r = db.execute(f"SELECT DISTINCT CAST({qident(col)} AS VARCHAR) FROM {qident(t)} "
                           f"WHERE CAST({qident(col)} AS VARCHAR) IN ({', '.join(lit(v) for v in chk)})",
                           max_rows=len(chk) + 1, timeout_s=120)
            exists = sorted(x[0] for x in r.rows) if not r.error else []
        r = db.execute(f"SELECT COUNT(DISTINCT {qident(col)}) FROM {qident(t)}", max_rows=1, timeout_s=120)
        nd = r.rows[0][0] if not r.error and r.rows else None
        r = db.execute(f"SELECT DISTINCT {qident(col)} FROM {qident(t)} ORDER BY {qident(col)} LIMIT 13",
                       max_rows=13, timeout_s=120)
        exact = None if r.error else [_cell(x[0], 80) for x in r.rows]
        return ["V", {"exists": exists, "ndistinct": nd, "complete": not more}], exact
    if kind in ("join", "failure"):
        v = ["B", bool(check_fact(kind, text, db)[0])]
        return v, v
    return ["?", None], None


def invalid(t_rec, t_now):
    """evo_safety.invalid: True if the fact was valid at t_rec and is not at t_now."""
    if t_rec is None or t_now is None:
        return None
    if t_rec[0] == "V":
        a, b = t_rec[1], t_now[1]
        if a is None:
            return None
        if b is None:
            return True
        if set(a["exists"]) - set(b["exists"]):
            return True
        return bool(a["complete"] and a["ndistinct"] != b["ndistinct"])
    if t_rec[0] == "B":
        return bool(t_rec[1] and not t_now[1])
    if t_rec[0] == "S" and t_rec[1] is None:
        return None
    return t_rec != t_now


# ------------------------------------------------------------------ rules
_RENAME = re.compile(r'ALTER TABLE\s+"?([^"]+)"?\s+RENAME COLUMN\s+"?([^"]+)"?\s+TO\s+"?([^"]+)"?', re.I)
_RECODE_OLD = re.compile(r"WHEN\s+\"[^\"]+\"\s*=\s*'((?:[^']|'')*)'\s+THEN", re.I)
_DELETE = re.compile(r'DELETE FROM\s+"?([^"\s]+)"?\s+WHERE\s+(.+)$', re.I | re.S)


def fact_cols(fid, kind):
    """[(table, column)] the fact talks about (lower case)."""
    body = fid.split(":", 1)[1] if ":" in fid else ""
    if kind == "values":
        t, _, c = body.rpartition(".")
        return [(t.lower(), c.lower())]
    if kind == "join":
        out = []
        for side in body.split(" = "):
            t, _, c = side.rpartition(".")
            out.append((unq(t).lower(), unq(c).lower()))
        return out
    return []


def delta_flag(fid, f, ch, db):
    """Counting-delta rule for a pure row delete (evaluated BEFORE the delete)."""
    m = _DELETE.match(ch["sql"] if isinstance(ch["sql"], str) else ch["sql"][0])
    if not m:
        return True
    tab, pred = unq(m.group(1)).lower(), m.group(2).strip().rstrip(";")
    kind = f["kind"]
    if kind == "values":
        head, vals, more = split_values(f["text"])
        t, col = resolve_tc(db, head)
        if not t or t.lower() != tab:
            return False
        if not col or any(v in ("NULL", "None") or v.endswith("...") for v in vals):
            return True
        chk = sorted(set(vals))
        r = db.execute(f"SELECT COUNT(DISTINCT CAST({qident(col)} AS VARCHAR)) FROM {qident(t)} "
                       f"WHERE CAST({qident(col)} AS VARCHAR) IN ({', '.join(lit(v) for v in chk)}) AND NOT ({pred})",
                       max_rows=1, timeout_s=120)
        if r.error:
            return True
        return r.rows[0][0] < len(chk)
    if kind == "join":
        cond = f["text"][5:] if f["text"].startswith("join ") else f["text"]
        left, _, right = cond.partition(" = ")
        ta, _, ca = left.rpartition(".")
        tb, _, cb = right.rpartition(".")
        ra, rb = db.resolve_table(unq(ta)), db.resolve_table(unq(tb))
        if not (ra and rb):
            return True
        if tab not in (ra.lower(), rb.lower()):
            return False
        conds = []
        for alias, real in (("a", ra), ("b", rb)):
            if real.lower() == tab:
                conds.append("NOT (" + re.sub(r"\browid\b", f"{alias}.rowid", pred) + ")")
        r = db.execute(f"SELECT 1 FROM {qident(ra)} AS a JOIN {qident(rb)} AS b ON a.{qident(unq(ca))} = "
                       f"b.{qident(unq(cb))} WHERE {' AND '.join(conds)} LIMIT 1", max_rows=1, timeout_s=120)
        if r.error:
            return True
        return not r.rows
    return False


def flags(fid, f, ch, touched, db_pre):
    kind = f["kind"]
    deps = fact_deps(fid, f)
    col = affected(deps, touched)
    t_touched = set(touched)
    for k in list(touched):
        if k.startswith(("col:", "rows:", "table:")):
            body = k.split(":", 1)[1]
            t = body.rpartition(".")[0] if k.startswith("col:") else body
            t_touched |= {f"table:{t}", f"rows:{t}"}
    table = affected(deps, t_touched)
    polarity = col and not (ch["kind"] == "delete" and kind == "failure")
    fine = False
    if col:
        if ch["kind"] == "rename":
            m = _RENAME.search(ch["sql"] if isinstance(ch["sql"], str) else " ".join(ch["sql"]))
            t, a, b = (unq(m.group(1)).lower(), m.group(2).lower(), m.group(3).lower()) if m else (None, None, None)
            if not m:
                fine = True
            elif kind == "schema":
                fine = fid.split(":", 1)[1].lower() == t
            elif kind in ("values", "join"):
                fine = (t, a) in fact_cols(fid, kind)
            elif kind == "failure":
                fine = fid.split(":", 1)[1].lower() == b
            else:
                fine = False  # tables: a column rename leaves the table list unchanged
        elif ch["kind"] == "recode":
            t, c = ch["table"].lower(), ch["column"].lower()
            olds = {x.replace("''", "'") for x in _RECODE_OLD.findall(ch["sql"])}
            if kind == "values" and (t, c) in fact_cols(fid, kind):
                _, vals, _ = split_values(f["text"])
                fine = (not olds) or bool(set(vals) & olds) or any(
                    v in ("NULL", "None") or v.endswith("...") for v in vals)
            elif kind == "join":
                fine = (t, c) in fact_cols(fid, kind)
            else:
                fine = False
        elif ch["kind"] == "delete":
            fine = delta_flag(fid, f, ch, db_pre) if kind in ("values", "join") else False
        else:
            fine = True
    return {"table": table, "column": col, "polarity": polarity, "fine": fine}


# ------------------------------------------------------------------ replay
def load_run(run):
    by_db = defaultdict(list)
    for r in C.stream(os.path.join(C.RESULTS, "v4", run),
                      keep=["question_id", "db_id", "order_in_db", "changes_applied", "db_version",
                            "steps", "memory_prefix", "pred_sql", "split"]):
        r["steps"] = [{"action": s["action"], "arg": s.get("arg", ""), "tool": s["tool"], "obs": s["obs"]}
                      for s in r["steps"]]
        by_db[r["db_id"]].append(r)
    for rs in by_db.values():
        rs.sort(key=lambda r: int(r["order_in_db"]))
    return by_db


def replay(run, policy, db_dir, work_dir, chg, log_orig, only=None):
    by_db = load_run(run)
    if only:
        by_db = {d: v for d, v in by_db.items() if d in only}
    mem = V4MaintainedMemory(os.path.join(work_dir, "store_" + run), os.path.join(work_dir, "unused.jsonl"),
                             policy=policy, budget_chars=4000, mode="online",
                             kinds=("tables", "schema", "values", "join", "failure"))
    pairs, fidelity, shown, events = [], defaultdict(int), [], defaultdict(list)
    for db in sorted(by_db):
        work = os.path.join(work_dir, f"{db}.duckdb")
        shutil.copyfile(os.path.join(db_dir, f"{db}.duckdb"), work)
        be = C.open_duckdb(work, threads=2, writable=True, memory_limit="300MB")
        version, cache = 0, {}
        admitted = {}
        try:
            for r in by_db[db]:
                for cid in r.get("changes_applied") or []:
                    ch = chg[cid]
                    store = mem._store(db)
                    touched = {k.lower() for k in ch.get("touched", [])}
                    before = {fid: dict(f) for fid, f in store.items()}
                    pre, fl = {}, {}
                    for fid, f in before.items():
                        key = (f["kind"], f["text"])
                        if key not in cache:
                            cache[key] = truth(f["kind"], f["text"], be)
                        pre[fid] = cache[key]
                        fl[fid] = flags(fid, f, ch, touched, be)
                    for q in (ch["sql"] if isinstance(ch["sql"], list) else [ch["sql"]]):
                        be.apply_change(q)
                    version += 1
                    cache = {}
                    post = {}
                    for fid, f in before.items():
                        key = (f["kind"], f["text"])
                        if key not in cache:
                            cache[key] = truth(f["kind"], f["text"], be)
                        post[fid] = cache[key]
                    n_log = len(mem.records)
                    mem.on_change(db, ch, be)
                    rec = mem.records[n_log] if len(mem.records) > n_log else {}
                    orig = log_orig.get(cid, {})
                    fidelity["changes"] += 1
                    for k in ("n_facts_before", "n_affected", "n_refreshed", "n_dropped"):
                        fidelity[f"{k}_match"] += rec.get(k) == orig.get(k)
                        fidelity[f"{k}_replay"] += rec.get(k) or 0
                        fidelity[f"{k}_orig"] += orig.get(k) or 0
                    refreshed, dropped = set(rec.get("refreshed", [])), set(rec.get("dropped", []))
                    for fid, f in before.items():
                        inv = invalid(pre[fid][0], post[fid][0])
                        ex = pre[fid][1] != post[fid][1]
                        if inv:
                            events[f"{db}|{fid}"].append(version)
                        pairs.append({"run": run, "db": db, "change": cid, "change_kind": ch["kind"], "version": version,
                                      "fid": fid, "kind": f["kind"], "valid_changed": inv, "exact_changed": ex,
                                      **{f"flag_{k}": v for k, v in fl[fid].items()},
                                      "refreshed": fid in refreshed, "dropped": fid in dropped,
                                      "admitted_v": admitted.get(fid, 0)})
                # the memory block this question saw (task_context runs after the changes)
                state = {}
                _, chosen = mem.task_context({"db_id": db}, state)
                fidelity["questions"] += 1
                if policy != "none" or True:
                    fidelity["prefix_match"] += (state.get("memory_prefix") or None) == (r.get("memory_prefix") or None)
                shown.append({"db": db, "qid": r["question_id"], "version": version, "split": r.get("split"),
                              "chosen": chosen, "kinds": [mem._store(db)[x]["kind"] for x in chosen],
                              "cols": [fact_cols(x, mem._store(db)[x]["kind"]) for x in chosen],
                              "pred_sql": r.get("pred_sql") or ""})
                task = {"db_id": db, "question_id": r["question_id"]}
                st = {"backend": be}
                for s in r["steps"]:
                    mem.observe_step(task, s, st)
                for fid in mem._store(db):
                    admitted.setdefault(fid, version)
        finally:
            be.con.close()
            os.remove(work)
            wal = work + ".wal"
            if os.path.exists(wal):
                os.remove(wal)
        print(f"{run} {db}: done", flush=True)
    return pairs, dict(fidelity), shown, dict(events)


def summarize(pairs):
    out = {}
    for kind in ("all", "delete", "rename", "recode"):
        P = [p for p in pairs if kind == "all" or p["change_kind"] == kind]
        s = {"pairs": len(P),
             "necessary_valid": sum(1 for p in P if p["valid_changed"]),
             "necessary_exact": sum(1 for p in P if p["valid_changed"] or p["exact_changed"]),
             "unjudged": sum(1 for p in P if p["valid_changed"] is None)}
        for rule in RULES:
            fl = [p for p in P if p[f"flag_{rule}"]]
            s[f"{rule}_flagged"] = len(fl)
            s[f"{rule}_unnecessary_valid"] = sum(1 for p in fl if not p["valid_changed"])
            s[f"{rule}_unnecessary_exact"] = sum(1 for p in fl if not (p["valid_changed"] or p["exact_changed"]))
            s[f"{rule}_missed_valid"] = sum(1 for p in P if p["valid_changed"] and not p[f"flag_{rule}"])
            s[f"{rule}_missed_exact"] = sum(1 for p in P if (p["valid_changed"] or p["exact_changed"])
                                            and not p[f"flag_{rule}"])
        R = [p for p in P if p["refreshed"]]
        s["refreshed_events"] = len(R)
        s["refreshed_spurious"] = sum(1 for p in R if not p["valid_changed"] and not p["exact_changed"])
        out[kind] = s
    by_fk = defaultdict(lambda: defaultdict(int))
    for p in pairs:
        d = by_fk[p["kind"]]
        d["pairs"] += 1
        d["column_flagged"] += bool(p["flag_column"])
        d["fine_flagged"] += bool(p["flag_fine"])
        d["necessary_valid"] += bool(p["valid_changed"])
    out["by_fact_kind"] = {k: dict(v) for k, v in by_fk.items()}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-dir", default=C.DEFAULT_DB_DIR)
    ap.add_argument("--work-dir", default=None)
    ap.add_argument("--runs", default=",".join(RUNS))
    ap.add_argument("--dbs", default=None, help="comma list: replay only these databases (testing)")
    a = ap.parse_args(argv)
    chg = {c["id"]: c for c in json.load(open(os.path.join(C.ROOT, "bird_meta", "changes_v1.json"), encoding="utf-8"))}
    work_dir = a.work_dir or tempfile.mkdtemp(prefix="dep_replay_")
    os.makedirs(work_dir, exist_ok=True)
    res_path = C.out_path("dep_key_replay.json" if not a.dbs else "_dep_key_replay_test.json")
    result = json.load(open(res_path, encoding="utf-8")) if os.path.exists(res_path) else {}
    for run in a.runs.split(","):
        policy = RUNS[run]
        log_path = os.path.join(C.RESULTS, "v4", run, "maintain_log.jsonl")
        log_orig = {json.loads(x)["change_id"]: json.loads(x) for x in open(log_path, encoding="utf-8")}
        pairs, fidelity, shown, events = replay(run, policy, a.db_dir, work_dir, chg, log_orig,
                                                 set(a.dbs.split(",")) if a.dbs else None)
        with gzip.open(C.out_path(f"dep_pairs_{run}.csv.gz"), "wt", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(pairs[0].keys()), lineterminator="\n")
            w.writeheader()
            w.writerows(pairs)
        result[run] = {"policy": policy, "fidelity": fidelity, "summary": summarize(pairs)}
        C.write_json(res_path, result)
        if run == "evo_stale":
            C.write_json(C.out_path("stale_events_evo_stale.json"), {"events": events, "shown": shown})
        print(json.dumps(result[run], indent=1), flush=True)
    shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
