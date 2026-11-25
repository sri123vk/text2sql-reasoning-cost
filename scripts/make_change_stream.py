#!/usr/bin/env python3
"""Build an evolving-database workload: a stream of data and schema changes applied
between questions, with every affected gold query rewritten and checked.

Changes are chosen to preserve each question's meaning, so a correct agent can still
answer every question; only facts learned before the change go stale:

  recode   a text column with few distinct values is re-cased (e.g. 'Legal' -> 'LEGAL',
           'M' -> 'm'); gold literals compared to the column are rewritten.
           Stale fact: "<t>.<c> values: Legal, Banned".          touched: col:<t>.<c>
  rename   a column is renamed to <table>_<column>; gold references are rewritten.
           Stale facts: the table's schema, joins on the column. touched: catalog, table:<t>, col:<t>.<c>
  delete   about 5% of a table's rows are deleted (gold unchanged; its answer may change).
           Stale facts: values that no longer exist, joins.     touched: rows:<t>

Each change targets a column or table used by a LATER question's gold SQL on that
database, so stale memory can matter. Before a change is accepted, every rewritten
gold query is executed on a scratch copy of the database after the change and must
give the original answer (renames and deletes of unrelated rows aside: for recodes the
original answer is compared after re-casing; for deletes gold is not rewritten and its
new answer is simply the reference). Changes whose rewrite cannot be checked are skipped.

Usage:
  python scripts/make_change_stream.py --tasks bird_meta/subset.json --db-dir <duckdb dir> \
      --split heldout --period 4 --seed 0 --out changes_v1.json
Writes the change list (for run_agent.py --change-stream) and a report next to it.
"""
import argparse
import json
import os
import random
import shutil
import sys
import tempfile
from collections import OrderedDict

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.scope import traverse_scope

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rr.db import DuckDBBackend, qident  # noqa: E402
from rr.normalize import result_key  # noqa: E402

READ = "sqlite"   # gold_sql_target keeps SQLite-style backticks, which DuckDB also accepts
WRITE = "duckdb"


def schema_of(be):
    return {t.lower(): {c.lower(): c for c, _ in be.columns(t)} for t in be.tables()}


def column_refs(sql, schema):
    """[(column_node, table_lower, column_lower)] for every column the query references."""
    tree = sqlglot.parse_one(sql, read=READ)
    out, seen = [], set()
    for scope in traverse_scope(tree):
        alias_to_table = {}
        for name, src in scope.sources.items():
            if isinstance(src, exp.Table):
                alias_to_table[name.lower()] = src.name.lower()
        for col in scope.columns:
            if id(col) in seen:
                continue
            seen.add(id(col))
            c = col.name.lower()
            if col.table:
                t = alias_to_table.get(col.table.lower(), col.table.lower())
            else:
                cands = [t for t in alias_to_table.values() if c in schema.get(t, {})]
                if len(cands) != 1:
                    continue
                t = cands[0]
            if t in schema and c in schema[t]:
                out.append((col, t, c))
    return tree, out


def run_key(be, sql, mapping=None):
    # on be.con itself, not a cursor: a cursor is a separate connection and does not see
    # the uncommitted change being checked inside try_change's transaction
    try:
        rows = be.con.execute(sql).fetchall()
    except Exception:  # noqa: BLE001
        return None
    if mapping:
        rows = [tuple(mapping.get(v, v) if isinstance(v, str) else v for v in row) for row in rows]
    return result_key(rows)[0]


def recase(v):
    if v.upper() != v:
        return v.upper()
    if v.lower() != v:
        return v.lower()
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--db-dir", required=True)
    ap.add_argument("--split", default="heldout")
    ap.add_argument("--period", type=int, default=4, help="a change before every period-th question")
    ap.add_argument("--first", type=int, default=3, help="no change before this position")
    ap.add_argument("--kinds", default="recode,rename,delete")
    ap.add_argument("--max-distinct", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    kinds = a.kinds.split(",")

    tasks = [t for t in json.load(open(a.tasks, encoding="utf-8")) if a.split == "all" or t.get("split") == a.split]
    by_db = OrderedDict()
    for t in tasks:
        by_db.setdefault(t["db_id"], []).append(t)

    changes, report = [], {"per_db": {}, "skipped": []}
    tmp = tempfile.mkdtemp()
    try:
        for db_id, qs in by_db.items():
            work = os.path.join(tmp, f"{db_id}.duckdb")
            shutil.copyfile(os.path.join(a.db_dir, f"{db_id}.duckdb"), work)
            be = DuckDBBackend(work, writable=True)
            gold = {t["question_id"]: (t.get("gold_sql_target") or t["gold_sql"]) for t in qs}
            n_made, used = 0, set()
            for pos in range(a.first, len(qs), a.period):
                future = qs[pos:]
                schema = schema_of(be)
                # columns referenced by future golds, with the questions that use them
                uses = {}
                for t in future:
                    try:
                        _, refs = column_refs(gold[t["question_id"]], schema)
                    except Exception:  # noqa: BLE001
                        continue
                    for _, tl, cl in refs:
                        uses.setdefault((tl, cl), set()).add(t["question_id"])
                cands = sorted(uses, key=lambda k: (-len(uses[k]), k))
                rng.shuffle(cands)
                cands.sort(key=lambda k: -len(uses[k]))  # most-used first, ties random
                order = kinds[:]
                rng.shuffle(order)
                made = None
                for kind in order:
                    for (tl, cl) in cands:
                        if (kind, tl, cl) in used:
                            continue
                        made = try_change(kind, be, schema, tl, cl, future, gold, a, db_id, pos)
                        if made:
                            used.add((kind, tl, cl))
                            break
                    if made:
                        break
                if not made:
                    report["skipped"].append({"db_id": db_id, "pos": pos})
                    continue
                ch, overrides = made
                gold.update(overrides)
                ch["gold_overrides"] = {str(k): v for k, v in overrides.items()}
                changes.append(ch)
                n_made += 1
            report["per_db"][db_id] = {"questions": len(qs), "changes": n_made}
            be.con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # the harness keeps the latest override per question: give each change the full current gold
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(changes, f, indent=1)
    report["n_changes"] = len(changes)
    report["by_kind"] = {k: sum(1 for c in changes if c["kind"] == k) for k in kinds}
    with open(os.path.splitext(a.out)[0] + "_report.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=1)
    print(json.dumps({k: v for k, v in report.items() if k != "skipped"}, indent=1))
    print(f"skipped positions: {len(report['skipped'])}; wrote {a.out}")


def try_change(kind, be, schema, tl, cl, future, gold, a, db_id, pos):
    """Apply one candidate change to the scratch DB if every affected gold checks out.
    Returns (change, {qid: new_gold}) or None (the scratch DB is left unchanged)."""
    t, c = be.resolve_table(tl), schema[tl][cl]
    affected = []
    for q in future:
        try:
            _, refs = column_refs(gold[q["question_id"]], schema)
        except Exception:  # noqa: BLE001
            continue
        if any(x == tl and y == cl for _, x, y in refs) or (kind == "delete" and any(x == tl for _, x, _ in refs)):
            affected.append(q["question_id"])
    if not affected:
        return None
    before = {qid: run_key(be, gold[qid]) for qid in affected}
    if any(v is None for v in before.values()):
        return None

    if kind == "recode":
        ty = dict(be.columns(t)).get(c, "")
        if "VARCHAR" not in ty.upper() and "TEXT" not in ty.upper():
            return None
        r = be.execute(f"SELECT DISTINCT {qident(c)} FROM {qident(t)} LIMIT {a.max_distinct + 1}", timeout_s=60)
        vals = [v for (v,) in r.rows if isinstance(v, str)] if not r.error else []
        if not vals or len(r.rows) > a.max_distinct:
            return None
        mapping = {v: recase(v) for v in vals if recase(v)}
        if not mapping or len(set(mapping.values()) | (set(vals) - set(mapping))) != len(vals):
            return None  # not injective
        new_gold = {}
        for qid in affected:
            tree, refs = column_refs(gold[qid], schema)
            ids = {id(n) for n, x, y in refs if x == tl and y == cl}
            for node in tree.find_all(exp.EQ, exp.NEQ, exp.In):
                ops = [node.this] + (node.expressions if isinstance(node, exp.In) else [node.expression])
                if not any(isinstance(o, exp.Column) and id(o) in ids for o in ops):
                    continue
                for o in ops:
                    if isinstance(o, exp.Literal) and o.is_string and o.this in mapping:
                        o.replace(exp.Literal.string(mapping[o.this]))
            new_gold[qid] = tree.sql(dialect=WRITE)
        case = "CASE " + " ".join(f"WHEN {qident(c)} = '{k.replace(chr(39), chr(39) * 2)}' THEN "
                                  f"'{v.replace(chr(39), chr(39) * 2)}'" for k, v in mapping.items()) + \
               f" ELSE {qident(c)} END"
        sql = f"UPDATE {qident(t)} SET {qident(c)} = {case}"
        touched = [f"col:{tl}.{cl}"]
        check_map = mapping
    elif kind == "rename":
        new = f"{t}_{c}".replace(" ", "_")
        if new.lower() in schema[tl] or len(new) > 60:
            return None
        new_gold = {}
        for qid in affected:
            tree, refs = column_refs(gold[qid], schema)
            for n, x, y in refs:
                if x == tl and y == cl:
                    n.set("this", exp.to_identifier(new, quoted=True))
            new_gold[qid] = tree.sql(dialect=WRITE)
        sql = f"ALTER TABLE {qident(t)} RENAME COLUMN {qident(c)} TO {qident(new)}"
        touched = ["catalog", f"table:{tl}", f"col:{tl}.{cl}"]
        check_map = None
    elif kind == "delete":
        n = be.execute(f"SELECT count(*) FROM {qident(t)}").rows[0][0]
        if n < 40:
            return None
        sql = f"DELETE FROM {qident(t)} WHERE rowid % 20 = {pos % 20}"
        new_gold = {}
        touched = [f"rows:{tl}"]
        check_map = None
    else:
        return None

    # the answer each rewritten gold must give after the change: the original answer
    # (renames), or the original answer with values re-cased (recodes)
    expected = {qid: (run_key(be, gold[qid], check_map) if check_map else before[qid]) for qid in affected}
    # apply on the scratch copy and check every affected gold
    be.con.execute("BEGIN TRANSACTION")
    try:
        be.apply_change(sql)
        ok = True
        for qid in affected:
            k = run_key(be, new_gold.get(qid, gold[qid]))
            if k is None:
                ok = False
            elif kind != "delete" and k != expected[qid]:
                ok = False
            if not ok:
                break
        if ok:
            # every later gold on this database must still run (catches references the
            # column resolver missed, e.g. superhero q738 after renaming superhero.id)
            ok = all(run_key(be, new_gold.get(q["question_id"], gold[q["question_id"]])) is not None
                     for q in future)
    except Exception:  # noqa: BLE001
        ok = False
    if not ok:
        be.con.execute("ROLLBACK")
        be._tables, be._cols = None, {}
        return None
    be.con.execute("COMMIT")
    ch = {"id": f"{db_id}:{pos}:{kind}:{tl}.{cl}", "db_id": db_id, "before_qid": future[0]["question_id"],
          "kind": kind, "table": t, "column": c, "sql": sql, "touched": touched,
          "affected_qids": affected}
    return ch, new_gold


if __name__ == "__main__":
    main()
