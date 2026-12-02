#!/usr/bin/env python3
"""Offline check 1: are the memory facts' defining queries deterministic?

theory.md R1 ("What breaks it" 1, validation (b)). For every fact kind we run the defining query
several times on the unchanged dev database and count how many distinct texts come back:

  values (v4 MaintainedMemory refresh, used by the evo runs)
        SELECT DISTINCT c FROM t LIMIT 13                        (no ORDER BY)
  values (current rr/maintained_memory.py)
        SELECT DISTINCT c FROM t ORDER BY c LIMIT 13
  schema example values (rr/memory_v5.py, db_memory_v5 "rich" schema facts, deployed in v5)
        SELECT * FROM t LIMIT 20, first non-empty cell per column
  schema example values (rr/maintained_memory_v5.py, working tree)
        SELECT * FROM t ORDER BY rowid LIMIT 20
  key-join check (rr/memory_v5.py _key_join): uniqueness + containment aggregates -> boolean
  tables / schema column list: information_schema with ORDER BY (rr/db.py)
  join existence / failure / loc: boolean or catalog lookups (deterministic by construction;
        the join existence check is re-run anyway)

Repeats: for each query, REPEATS runs on one connection and REPEATS runs on fresh connections, at
DuckDB threads 1, 2 (the evo and v5 runs used --db-threads 2) and 4.

Also compares the stored text of every values fact in the non-evolving v4/v5 memory stores with
what a refresh would write on the same (unchanged) database: a difference there is a refresh
that rewrites a fact with no data change ("spurious refresh").

Facts come from results/v4/*/memory and results/v5/*/memory (evo stores are skipped for the
stored-text comparison because their databases were changed).

  python scripts/analysis/offline_checks/determinism.py [--db-dir ../bird_duckdb/duckdb]
Outputs: results/analysis/offline_checks/determinism.json, determinism_values.csv
"""
import argparse
import gc
import glob
import json
import os
from collections import defaultdict

import oc_common as C
from rr.db import qident
from rr.tools import _cell

MAXV = 12
THREADS = (1, 2, 4)


def load_facts():
    """db -> {kind -> {fid: [(run, text), ...]}} from every non-evo memory store, plus evo values columns."""
    facts = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    evo_cols = defaultdict(set)
    for d in sorted(glob.glob(os.path.join(C.RESULTS, "v[45]", "*", "memory"))):
        run = os.path.relpath(os.path.dirname(d), C.RESULTS).replace("\\", "/")
        for p in glob.glob(os.path.join(d, "*.json")):
            db = os.path.basename(p)[:-5]
            store = json.load(open(p, encoding="utf-8"))
            for fid, f in store.items():
                if "/evo_" in "/" + run:
                    if f["kind"] == "values":
                        evo_cols[db].add(f["text"].partition(" values: ")[0])
                    continue
                facts[db][f["kind"]][fid].append((run, f["text"]))
    return facts, evo_cols


def resolve_tc(be, head):
    t_txt, _, c_txt = head.rpartition(".")
    t = be.resolve_table(t_txt.strip().strip('"`'))
    if not t:
        return None, None
    c = next((c for c, _ in be.columns(t) if c.lower() == c_txt.strip().strip('"`').lower()), None)
    return t, c


def values_text(be, head, t, c, ordered):
    q = (f"SELECT DISTINCT {qident(c)} FROM {qident(t)} " + (f"ORDER BY {qident(c)} " if ordered else "")
         + f"LIMIT {MAXV + 1}")
    r = be.execute(q, max_rows=MAXV + 1, timeout_s=120)
    if r.error:
        return "ERROR " + r.error[:80]
    if not r.rows:
        return None
    vals = [_cell(row[0], 80) for row in r.rows[:MAXV]]
    return f"{head} values: " + ", ".join(vals) + (" ..." if len(r.rows) > MAXV else "")


def example_text(be, t, ordered):
    q = f"SELECT * FROM {qident(t)} " + ("ORDER BY rowid " if ordered else "") + "LIMIT 20"
    r = be.execute(q, max_rows=20, timeout_s=120)
    if r.error:
        return "ERROR " + r.error[:80]
    ex = []
    for i, c in enumerate(r.columns):
        v = next((str(row[i]) for row in r.rows if row[i] is not None and str(row[i]).strip() != ""), None)
        ex.append(f"{c}={v[:24] if v else v}")
    return "; ".join(ex)


def key_join(be, cond):
    left, _, right = cond.partition(" = ")
    ta, _, ca = left.rpartition(".")
    tb, _, cb = right.rpartition(".")
    ra, rb = be.resolve_table(ta), be.resolve_table(tb)
    if not (ra and rb and ca and cb):
        return None
    out = []
    for t, c in ((ra, ca), (rb, cb)):
        r = be.execute(f"SELECT COUNT({qident(c)}) = COUNT(DISTINCT {qident(c)}) FROM {qident(t)}", 1, 60)
        out.append(None if r.error else bool(r.rows[0][0]))
    for (t1, c1), (t2, c2) in (((ra, ca), (rb, cb)), ((rb, cb), (ra, ca))):
        r = be.execute(f"SELECT AVG(CASE WHEN x IN (SELECT {qident(c2)} FROM {qident(t2)}) THEN 1.0 ELSE 0 END) "
                       f"FROM (SELECT DISTINCT {qident(c1)} AS x FROM {qident(t1)} WHERE {qident(c1)} IS NOT NULL)",
                       1, 60)
        out.append(None if r.error or r.rows[0][0] is None else repr(float(r.rows[0][0])))
    r = be.execute(f"SELECT 1 FROM {qident(ra)} AS a JOIN {qident(rb)} AS b ON a.{qident(ca)} = b.{qident(cb)} LIMIT 1",
                   1, 60)
    out.append(None if r.error else bool(r.rows))
    return json.dumps(out)


def repeat(db_file, fn, repeats):
    """{threads: [results]}: `repeats` runs on one connection + `repeats` on fresh connections."""
    res = {}
    for th in THREADS:
        outs = []
        be = C.open_duckdb(db_file, threads=th)
        try:
            outs += [fn(be) for _ in range(repeats)]
        finally:
            be.con.close()
        for _ in range(repeats):
            be = C.open_duckdb(db_file, threads=th)
            try:
                outs.append(fn(be))
            finally:
                be.con.close()
        res[th] = outs
    return res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--db-dir", default=C.DEFAULT_DB_DIR)
    ap.add_argument("--repeats", type=int, default=3)
    a = ap.parse_args(argv)
    facts, evo_cols = load_facts()
    part_dir = C.out_path("_determinism_parts")
    os.makedirs(part_dir, exist_ok=True)
    for db in sorted(set(facts) | set(evo_cols)):
        part = os.path.join(part_dir, f"{db}.json")
        if os.path.exists(part):
            continue
        rows, summary = [], defaultdict(lambda: defaultdict(int))
        f = os.path.join(a.db_dir, f"{db}.duckdb")
        if not os.path.exists(f):
            print("missing", f)
            continue
        be0 = C.open_duckdb(f, threads=1)
        targets = {}
        for head in sorted({fl[0][1].partition(" values: ")[0] for fl in facts[db]["values"].values()}
                           | evo_cols[db]):
            t, c = resolve_tc(be0, head)
            if t and c:
                nr = be0.execute(f"SELECT COUNT(*), COUNT(DISTINCT {qident(c)}) FROM {qident(t)}", 1, 120)
                targets[head] = (t, c, nr.rows[0] if not nr.error else (None, None))
        schema_tables = [t for t in (be0.resolve_table(fid.split(":", 1)[1]) for fid in sorted(facts[db]["schema"])) if t]
        be0.con.close()  # one DuckDB instance per file per process: fresh connections must not share it
        # ---- values facts: repeatability of both defining queries + stored text vs refresh
        stored = defaultdict(list)
        for fid, fl in facts[db]["values"].items():
            for run, text in fl:
                stored[text.partition(" values: ")[0]].append((run, text))
        for head, (t, c, (n_rows, n_dist)) in sorted(targets.items()):
            row = {"db": db, "column": f"{t}.{c}", "table_rows": n_rows, "n_distinct": n_dist}
            for ordered, tag in ((False, "v4"), (True, "ordered")):
                res = repeat(f, lambda be: values_text(be, head, t, c, ordered), a.repeats)
                for th, outs in res.items():
                    row[f"{tag}_distinct_texts_t{th}"] = len(set(outs))
                allouts = [o for outs in res.values() for o in outs]
                row[f"{tag}_distinct_texts_all"] = len(set(allouts))
                row[f"{tag}_sets_differ"] = len({frozenset(o.partition(' values: ')[2].removesuffix(' ...').split(', '))
                                                 for o in allouts if o}) > 1
                row[f"{tag}_text_t2"] = res[2][0]
            # stored text (agent-written or earlier refresh) vs a refresh now, same data
            n_st = n_diff_v4 = n_diff_ord = n_set_eq_ord = 0
            for run, text in stored.get(head, []):
                n_st += 1
                n_diff_v4 += text != row["v4_text_t2"]
                n_diff_ord += text != row["ordered_text_t2"]
                body = text.partition(" values: ")[2]
                ob = (row["ordered_text_t2"] or "").partition(" values: ")[2]
                if not body.endswith(" ...") and not ob.endswith(" ...") and \
                        set(body.split(", ")) == set(ob.split(", ")):
                    n_set_eq_ord += 1
            row.update(stored_facts=n_st, stored_ne_v4_refresh=n_diff_v4, stored_ne_ordered_refresh=n_diff_ord,
                       stored_complete_same_set_as_ordered=n_set_eq_ord)
            rows.append(row)
            s = summary["values"]
            s["columns"] += 1
            s["columns_v4_nondeterministic"] += row["v4_distinct_texts_all"] > 1
            s["columns_v4_nondeterministic_t2"] += row["v4_distinct_texts_t2"] > 1
            s["columns_v4_nondet_set_changes"] += row["v4_sets_differ"]
            s["columns_ordered_nondeterministic"] += row["ordered_distinct_texts_all"] > 1
            s["stored_facts"] += n_st
            s["stored_ne_v4_refresh"] += n_diff_v4
            s["stored_ne_ordered_refresh"] += n_diff_ord
            s["stored_complete_same_set_as_ordered"] += n_set_eq_ord
            print(f"{db} {t}.{c}: v4 {row['v4_distinct_texts_all']} texts, ordered {row['ordered_distinct_texts_all']}")
        # ---- rich schema example values (v5) on every table with a schema fact
        for t in schema_tables:
            for ordered, tag in ((False, "examples_v5"), (True, "examples_ordered")):
                res = repeat(f, lambda be: example_text(be, t, ordered), a.repeats)
                n = len({o for outs in res.values() for o in outs})
                summary[tag]["tables"] += 1
                summary[tag]["tables_nondeterministic"] += n > 1
                summary[tag]["tables_nondeterministic_t2"] += len(set(res[2])) > 1
        # ---- join facts: key-join check + existence check
        for fid in sorted(facts[db]["join"]):
            cond = fid.split(":", 1)[1]
            res = repeat(f, lambda be: key_join(be, cond), 1)
            outs = {o for v in res.values() for o in v}
            summary["join_checks"]["joins"] += 1
            summary["join_checks"]["nondeterministic"] += len(outs) > 1
        # ---- catalog queries
        res = repeat(f, lambda be: json.dumps([be.tables(), [be.columns(t) for t in be.tables()]]), 1)
        summary["catalog"]["dbs"] += 1
        summary["catalog"]["nondeterministic"] += len({o for v in res.values() for o in v}) > 1
        C.write_json(part, {"rows": rows, "summary": {k: dict(v) for k, v in summary.items()}})
        gc.collect()
    rows, summary = [], defaultdict(lambda: defaultdict(int))
    for p in sorted(glob.glob(os.path.join(part_dir, "*.json"))):
        d = json.load(open(p, encoding="utf-8"))
        rows += d["rows"]
        for k, v in d["summary"].items():
            for kk, vv in v.items():
                summary[k][kk] += vv
    C.write_csv(C.out_path("determinism_values.csv"), rows)
    out = {k: dict(v) for k, v in summary.items()}
    out["threads"] = THREADS
    out["repeats_per_mode"] = a.repeats
    C.write_json(C.out_path("determinism.json"), out)
    import shutil
    shutil.rmtree(part_dir, ignore_errors=True)  # per-database checkpoints of an interrupted run
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
