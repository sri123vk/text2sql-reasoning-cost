#!/usr/bin/env python3
"""Convert BIRD's SQLite databases to DuckDB and write a normalized task file.

Input:  <bird-dir>/dev.json and <bird-dir>/dev_databases/<db>/<db>.sqlite
Output: <out-dir>/duckdb/<db>.duckdb, <out-dir>/tasks.json, <out-dir>/prepare_log.json

Uses DuckDB's sqlite extension when it can be installed; a table that fails
type conversion is retried with all columns as VARCHAR and logged, so you can
see exactly which tables lost their types. If the extension is unavailable the
script copies rows through Python.
"""
import argparse
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rr.db import qident  # noqa: E402

TYPE_MAP = [("INT", "BIGINT"), ("REAL", "DOUBLE"), ("FLOA", "DOUBLE"), ("DOUB", "DOUBLE"),
            ("NUMERIC", "DOUBLE"), ("DECIMAL", "DOUBLE")]


def py_type(decl):
    d = (decl or "").upper()
    for k, v in TYPE_MAP:
        if k in d:
            return v
    return "VARCHAR"


def copy_with_extension(con, src, tables, log):
    con.execute(f"ATTACH '{src}' AS src (TYPE sqlite, READ_ONLY)")
    for t in tables:
        try:
            con.execute("SET sqlite_all_varchar=false")
            con.execute(f"CREATE TABLE {qident(t)} AS SELECT * FROM src.{qident(t)}")
            log.append({"table": t, "method": "sqlite_ext"})
        except Exception as e:  # noqa: BLE001
            con.execute(f"DROP TABLE IF EXISTS {qident(t)}")
            con.execute("SET sqlite_all_varchar=true")
            con.execute(f"CREATE TABLE {qident(t)} AS SELECT * FROM src.{qident(t)}")
            log.append({"table": t, "method": "sqlite_ext_all_varchar", "error": str(e)[:300]})
    con.execute("DETACH src")


def stored_type(decl, typeofs):
    """DuckDB type for a column from the storage classes SQLite actually holds.
    Dates/times stay VARCHAR: SQLite stores them as text and BIRD's gold SQL
    treats them as strings (strftime, SUBSTR, LIKE '2012%')."""
    d = (decl or "").upper()
    held = set(typeofs) - {"null"}
    if not held:
        return py_type(decl)  # all NULL: nothing to infer from, keep the declaration
    if "DATE" in d or "TIME" in d or not held <= {"integer", "real"}:
        return "VARCHAR"
    return "BIGINT" if held == {"integer"} else "DOUBLE"


def copy_by_stored_type(con, src, tables, log):
    """Per-column types from SQLite's typeof(), read through the sqlite
    extension as text and cast. A column holding any text (or blobs) stays
    VARCHAR; the rest of the table keeps its types."""
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    con.execute("SET sqlite_all_varchar=true")
    con.execute(f"ATTACH '{src}' AS src (TYPE sqlite, READ_ONLY)")
    for t in tables:
        cols, sel = [], []
        for c in s.execute(f"PRAGMA table_info({qident(t)})").fetchall():
            name, decl = c[1], c[2]
            typeofs = [r[0] for r in s.execute(f"SELECT DISTINCT typeof({qident(name)}) FROM {qident(t)}")]
            ty = stored_type(decl, typeofs)
            cols.append({"column": name, "declared": decl, "sqlite_typeof": sorted(typeofs), "duckdb": ty})
            sel.append(f"CAST({qident(name)} AS {ty}) AS {qident(name)}" if ty != "VARCHAR" else qident(name))
        con.execute(f"CREATE TABLE {qident(t)} AS SELECT {', '.join(sel)} FROM src.{qident(t)}")
        changed = [x for x in cols if x["duckdb"] != py_type(x["declared"])]
        log.append({"table": t, "method": "stored_type", "columns": cols,
                    "differs_from_declared": [x["column"] for x in changed]})
    con.execute("DETACH src")
    s.close()


def copy_with_python(con, src, tables, log):
    s = sqlite3.connect(src)
    s.text_factory = lambda b: b.decode("utf-8", errors="replace")
    for t in tables:
        cols = s.execute(f"PRAGMA table_info({qident(t)})").fetchall()
        defs = ", ".join(f"{qident(c[1])} {py_type(c[2])}" for c in cols)
        con.execute(f"CREATE TABLE {qident(t)} ({defs})")
        rows = s.execute(f"SELECT * FROM {qident(t)}").fetchall()
        ph = ", ".join("?" for _ in cols)
        try:
            con.executemany(f"INSERT INTO {qident(t)} VALUES ({ph})", rows)
            log.append({"table": t, "method": "python", "rows": len(rows)})
        except Exception as e:  # noqa: BLE001 - mixed-type columns: fall back to text
            con.execute(f"DROP TABLE {qident(t)}")
            defs = ", ".join(f"{qident(c[1])} VARCHAR" for c in cols)
            con.execute(f"CREATE TABLE {qident(t)} ({defs})")
            con.executemany(f"INSERT INTO {qident(t)} VALUES ({ph})",
                            [tuple(None if v is None else str(v) for v in r) for r in rows])
            log.append({"table": t, "method": "python_all_varchar", "error": str(e)[:300]})
    s.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--bird-dir", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--json", default="dev.json")
    p.add_argument("--db-subdir", default="dev_databases")
    p.add_argument("--force-python-copy", action="store_true")
    p.add_argument("--method", default="stored_type", choices=["sqlite_ext", "stored_type", "python"],
                   help="sqlite_ext: DuckDB's sqlite types (DATE columns become DATE); "
                        "stored_type: per-column types from SQLite typeof(), dates kept as text; "
                        "python: row copy with declared types (slow)")
    args = p.parse_args()
    if args.force_python_copy:
        args.method = "python"

    import duckdb

    with open(os.path.join(args.bird_dir, args.json), encoding="utf-8") as f:
        raw = json.load(f)
    tasks = []
    for i, r in enumerate(raw):
        tasks.append({"question_id": r.get("question_id", i), "db_id": r["db_id"],
                      "question": r["question"], "evidence": r.get("evidence", ""),
                      "gold_sql": r.get("SQL") or r.get("query"), "difficulty": r.get("difficulty")})
    os.makedirs(os.path.join(args.out_dir, "duckdb"), exist_ok=True)
    with open(os.path.join(args.out_dir, "tasks.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(tasks, f, indent=1)

    have_ext = False
    if args.method != "python":
        try:
            c = duckdb.connect()
            c.execute("INSTALL sqlite; LOAD sqlite;")
            have_ext = True
        except Exception as e:  # noqa: BLE001
            print(f"sqlite extension unavailable ({e}); using python copy", file=sys.stderr)

    log = {}
    for db_id in sorted({t["db_id"] for t in tasks}):
        src = os.path.join(args.bird_dir, args.db_subdir, db_id, f"{db_id}.sqlite")
        dst = os.path.join(args.out_dir, "duckdb", f"{db_id}.duckdb")
        if os.path.exists(dst):
            os.remove(dst)
        s = sqlite3.connect(src)
        tables = [r[0] for r in s.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                          "AND name NOT LIKE 'sqlite_%'")]
        s.close()
        con = duckdb.connect(dst)
        tl = []
        if have_ext and args.method == "stored_type":
            con.execute("LOAD sqlite")
            copy_by_stored_type(con, src, tables, tl)
        elif have_ext:
            con.execute("LOAD sqlite")
            copy_with_extension(con, src, tables, tl)
        elif args.method == "stored_type":
            sys.exit("stored_type needs DuckDB's sqlite extension")
        else:
            copy_with_python(con, src, tables, tl)
        con.close()
        log[db_id] = tl
        nv = sum(1 for x in tl if "all_varchar" in x["method"])
        print(f"{db_id}: {len(tables)} tables ({nv} as all-VARCHAR)", file=sys.stderr)
    with open(os.path.join(args.out_dir, "prepare_log.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(log, f, indent=1)


if __name__ == "__main__":
    main()
