#!/usr/bin/env python3
"""Check that BIRD's gold SQL returns the same result set on DuckDB as on the
original SQLite database, and cache the gold result keys used for scoring.

For each question: run gold on SQLite (reference); run it unchanged on the
target engine; if that errors or differs, retry with SQLGlot's
sqlite->duckdb transpilation (if SQLGlot is installed). Questions that never
match are excluded from the subset and reported.

Output parity.json: question_id -> {status, gold_sql_target, key, n_rows, ...}
status in {match_raw, match_transpiled, mismatch, target_error, sqlite_error}
"""
import argparse
import json
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rr.db import db_path, open_backend  # noqa: E402
from rr.normalize import result_key  # noqa: E402


def transpile(sql):
    try:
        import sqlglot
        return sqlglot.transpile(sql, read="sqlite", write="duckdb")[0]
    except Exception:  # noqa: BLE001 - missing package or parse failure
        return None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True)
    p.add_argument("--sqlite-dir", required=True, help="BIRD dev_databases directory")
    p.add_argument("--target-dir", required=True)
    p.add_argument("--target-engine", default="duckdb", choices=["duckdb", "sqlite"])
    p.add_argument("--out", required=True)
    p.add_argument("--timeout", type=float, default=120)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()

    with open(args.tasks, encoding="utf-8") as f:
        tasks = json.load(f)
    by_db = {}
    for t in tasks:
        by_db.setdefault(t["db_id"], []).append(t)

    def run_db(db_id):
        ref = open_backend("sqlite", db_path("sqlite", args.sqlite_dir, db_id))
        tgt = open_backend(args.target_engine, db_path(args.target_engine, args.target_dir, db_id))
        out = {}
        for t in by_db[db_id]:
            gold = t.get("gold_sql") or t.get("SQL")
            r = ref.execute(gold, timeout_s=args.timeout)
            if r.error:
                out[t["question_id"]] = {"status": "sqlite_error", "error": r.error}
                continue
            ref_key, n = result_key(r.rows)
            entry = {"n_rows": n, "key": ref_key, "sqlite_s": round(r.latency_s, 4)}
            x = tgt.execute(gold, timeout_s=args.timeout)
            if not x.error and result_key(x.rows)[0] == ref_key:
                entry.update(status="match_raw", gold_sql_target=gold, target_s=round(x.latency_s, 4))
            else:
                first_err = x.error
                tsql = transpile(gold)
                y = tgt.execute(tsql, timeout_s=args.timeout) if tsql else None
                if y is not None and not y.error and result_key(y.rows)[0] == ref_key:
                    entry.update(status="match_transpiled", gold_sql_target=tsql,
                                 target_s=round(y.latency_s, 4))
                else:
                    entry.update(status="target_error" if first_err else "mismatch",
                                 error=first_err or (y.error if y else None), transpiled=tsql)
            out[t["question_id"]] = entry
        return out

    results = {}
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for part in ex.map(run_db, list(by_db)):
            results.update(part)
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump({str(k): v for k, v in results.items()}, f, indent=1)
    c = Counter(v["status"] for v in results.values())
    print(json.dumps(dict(c), indent=1))


if __name__ == "__main__":
    main()
