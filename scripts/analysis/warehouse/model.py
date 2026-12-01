"""Warehouse-side query extraction and pricing.

extract_run(key, ...) turns one run's traces into a list of warehouse queries (dicts) with
scale-free attributes; price(...) turns those into $ at a data scale-up factor S.

Query categories
  metadata       list_tables / describe_table (+ the v5 rich-memory 20-row preview of a described
                 table). Priced by --metadata-mode: 'api' = free (tables.list, tables.get and
                 tabledata.list preview are free in BigQuery; SHOW/DESCRIBE are cloud-services in
                 Snowflake); 'sql' = an INFORMATION_SCHEMA query (10 MB minimum) per call, plus,
                 for describe, the SELECT * ... LIMIT n preview billed as a full scan of the table
                 (LIMIT does not reduce bytes billed in BigQuery).
  probe          a run_sql whose text differs from the question's final submitted SQL
  draft          a run_sql whose text equals the final submitted SQL
  submit         the submit action (the harness executes the submitted SQL)
  branch         branch_on_error candidate executions (the harness runs every candidate query)
  memory_verify  v5 memory join verification queries (uniqueness / containment checks)
  maintenance    evolving-database memory refresh (re-running 'values' / 'join' defining queries)

Billing rules (both warehouses)
  * Only referenced columns are read, the whole column (no partition pruning / clustering).
  * Queries that fail at parse / bind / catalog time are not billed (BigQuery bills nothing for
    a query that fails before execution); runtime failures (conversion, out-of-range, invalid
    input, timeout) are billed as a full execution.
  * Result cache (--result-cache): 'question' (default) = an identical SQL text already executed
    earlier in the same question is free (BigQuery / Snowflake 24 h result cache, no table change
    within a question); 'database' = identical text earlier on the same database in the run
    (not applied to evolving-database runs); 'none'.
  * BigQuery on-demand: max(bytes * S, 10 MiB * n_tables_referenced) at $6.25 / TiB.
  * Snowflake-style compute time: t = overhead_s + bytes * S / (throughput * size_multiplier);
    busy view bills sum(t) per second; session view bills the whole agent session (LLM time + t)
    because a warehouse with a 60 s auto-suspend never suspends between agent steps that are
    seconds apart; one warehouse is shared by --sf-sharing concurrent agents.
"""
import gzip
import json
import os
import re
from collections import defaultdict

import catalog as K
import sqlrefs

MIB = 2 ** 20
TIB = 2 ** 40
RUNTIME_ERR = re.compile(r"conversion error|out of range|invalid input error|timed out|interrupt|"
                         r"division by zero|overflow|out of memory", re.I)
SF_SIZES = {"XS": 1, "S": 2, "M": 4, "L": 8, "XL": 16, "2XL": 32}


def _norm_sql(s):
    return " ".join((s or "").split()).rstrip(";").strip().lower()


class RefCache:
    """(db, normalized sql) -> (tables, cols, method), persisted between invocations."""

    def __init__(self, path):
        self.path = path
        self.d = {}
        self.dirty = False
        if os.path.exists(path):
            with gzip.open(path, "rt", encoding="utf-8") as f:
                self.d = json.load(f)

    def get(self, db, sql, cat, schema):
        k = db + "\x00" + _norm_sql(sql)
        v = self.d.get(k)
        if v is None:
            t, c, m = sqlrefs.refs(sql, cat, schema)
            v = [sorted(t), sorted(list(x) for x in c), m]
            self.d[k] = v
            self.dirty = True
        return set(v[0]), {tuple(x) for x in v[1]}, v[2]

    def save(self):
        if self.dirty:
            with gzip.open(self.path, "wt", encoding="utf-8") as f:
                json.dump(self.d, f)
            self.dirty = False


def _bytes(cat, cols):
    return sum(cat.col_bytes(t, c) for t, c in cols)


def _err_billable(step):
    if not step["tool"].get("error"):
        return True
    if step["tool"].get("served_by") == "harness":
        return False
    return bool(RUNTIME_ERR.search(step.get("obs") or ""))


def extract_run(key, info, records, cats, rc, run_dir):
    """-> list of query dicts for one run (all questions; split kept for filtering)."""
    mechs = info.get("mechanisms") or ""
    v5mem = "db_memory_v5" in mechs
    evo = info.get("evo")
    out = []
    join_seen = set()           # memory_v5 _join_cache is per run (per process)
    db_seen = defaultdict(set)  # run-level result cache per database
    recs = sorted(records, key=lambda r: (r["db_id"], int(r.get("order_in_db", 0))))
    for r in recs:
        db = r["db_id"]
        cat = cats[db]
        schema = cats[db + "#schema"]
        final = _norm_sql(r.get("pred_sql"))
        q_seen = set()
        base = {"run": key, "qid": r["question_id"], "db": db, "split": r.get("split")}

        def add(step_i, action, cat_name, sql, n_exec=1, billable=True, tables=None, cols=None, method=""):
            if sql is not None:
                tables, cols, method = rc.get(db, sql, cat, schema)
            n = _norm_sql(sql) if sql is not None else None
            row = dict(base, step=step_i, action=action, category=cat_name, n_exec=n_exec,
                       billable=bool(billable), n_tables=len(tables or ()), n_cols=len(cols or ()),
                       bytes=_bytes(cat, cols or ()), method=method,
                       dup_q=bool(n and n in q_seen), dup_db=bool(n and n in db_seen[db] and not evo))
            out.append(row)
            if n and billable:
                q_seen.add(n)
                db_seen[db].add(n)
            return row

        for i, s in enumerate(r["steps"]):
            a = s.get("action")
            arg = s.get("arg") or ""
            if a == "list_tables":
                add(i, a, "metadata", None, tables=["*"], cols=[], method="meta")
            elif a == "describe_table":
                t = arg.strip().strip('"').strip("`").lower()
                ok = t in cat.cols and not s["tool"].get("error")
                cols = [(t, c) for c in cat.cols.get(t, {})] if ok else []
                add(i, a, "metadata", None, tables=[t] if ok else [], cols=cols, method="meta",
                    billable=ok)
                if ok and v5mem:  # rich-memory 20-row preview of the same table
                    add(i, "memory_preview", "metadata", None, tables=[t], cols=cols, method="meta")
            elif a in ("run_sql", "submit"):
                br = s.get("branches")
                if br:
                    n_ran = sum(1 for x in br.get("runs", []) if x)
                    if n_ran:
                        # candidate texts are not logged: each candidate that ran is priced like the
                        # chosen query; the chosen query itself is then a result-cache hit
                        add(i, a, "branch", arg, n_exec=n_ran)
                if not arg.strip() or s["tool"].get("served_by") == "harness":
                    continue
                if a == "submit":
                    c = "submit"
                else:
                    c = "draft" if _norm_sql(arg) == final and final else "probe"
                add(i, a, c, arg, billable=_err_billable(s))
                if v5mem and a in ("run_sql", "submit") and not s["tool"].get("error") and s["tool"].get("n_rows"):
                    _v5_join_verify(add, i, arg, cat, schema, join_seen, db)
    if evo:
        out.extend(_maintenance(key, run_dir, cats))
    return out


def _v5_join_verify(add, i, sql, cat, schema, seen, db):
    from rr import sqlutil
    for cond in sqlutil.join_conditions(sql):
        k = db + ":" + cond.lower()
        if k in seen:
            continue
        seen.add(k)
        left, _, right = cond.partition(" = ")
        ta, _, ca = left.rpartition(".")
        tb, _, cb = right.rpartition(".")
        ta, ca, tb, cb = ta.lower(), ca.lower(), tb.lower(), cb.lower()
        if ta not in cat.cols or tb not in cat.cols:
            continue
        # typical path: uniq(a), uniq(b), one containment check (reads both columns)
        add(i, "join_verify", "memory_verify", None, n_exec=1, tables=[ta], cols=[(ta, ca)], method="meta")
        add(i, "join_verify", "memory_verify", None, n_exec=1, tables=[tb], cols=[(tb, cb)], method="meta")
        add(i, "join_verify", "memory_verify", None, n_exec=1, tables=[ta, tb], cols=[(ta, ca), (tb, cb)],
            method="meta")


def _maintenance(key, run_dir, cats):
    p = os.path.join(run_dir, "maintain_log.jsonl")
    rows = []
    if not os.path.exists(p):
        return rows
    for line in open(p, encoding="utf-8"):
        ev = json.loads(line)
        db = ev["db_id"]
        cat = cats[db]
        for fid in ev.get("refreshed", []):
            kind, _, rest = fid.partition(":")
            tables, cols = [], []
            if kind == "values":
                t, _, c = rest.lower().rpartition(".")
                tables, cols = [t], [(t, c)]
            elif kind == "join":
                left, _, right = rest.lower().partition(" = ")
                ta, _, ca = left.rpartition(".")
                tb, _, cb = right.rpartition(".")
                tables, cols = [ta, tb], [(ta, ca), (tb, cb)]
            else:
                continue  # schema / tables facts: metadata, free
            rows.append({"run": key, "qid": None, "db": db, "split": "maintenance", "step": -1,
                         "action": "refresh", "category": "maintenance", "n_exec": 1, "billable": True,
                         "n_tables": len(tables), "n_cols": len(cols), "bytes": _bytes(cat, cols),
                         "method": "meta", "dup_q": False, "dup_db": False})
    return rows


# ---------------------------------------------------------------------------- pricing


def query_cost(q, scale, p, cat_bytes=None):
    """-> (bq_usd, sf_seconds) for one query dict at data scale `scale` under params p."""
    if not q["billable"]:
        return 0.0, 0.0
    if p["result_cache"] == "question" and q["dup_q"] and q["category"] != "branch":
        return 0.0, 0.0
    if p["result_cache"] == "database" and q["dup_db"] and q["category"] != "branch":
        return 0.0, 0.0
    n = q["n_exec"]
    minb = p["bq_min_mib"] * MIB
    if q["category"] == "metadata":
        if p["metadata_mode"] == "api":
            return 0.0, 0.0
        info_q = minb  # INFORMATION_SCHEMA query, billed at the minimum
        bq = info_q
        sf = p["sf_overhead_s"]
        if q["action"] in ("describe_table", "memory_preview"):
            if q["action"] == "memory_preview":
                bq = 0.0
                sf = 0.0
            b = q["bytes"] * scale
            bq += max(b, minb)
            sf += p["sf_overhead_s"] + b / p["sf_bps"]
        return bq / TIB * p["bq_usd_per_tib"], sf
    b = q["bytes"] * scale
    if q["n_tables"] == 0 and q["bytes"] == 0:
        bq_bytes = 0.0
    else:
        bq_bytes = max(b, minb * q["n_tables"])
    sf = p["sf_overhead_s"] + b / p["sf_bps"]
    return n * bq_bytes / TIB * p["bq_usd_per_tib"], n * sf


def sf_usd(seconds, p):
    return seconds / 3600 * p["sf_credits_per_hour"] * p["sf_usd_per_credit"]
