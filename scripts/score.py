#!/usr/bin/env python3
"""Execution-accuracy scoring (BIRD-style set equality of result rows).

Gold keys come from parity.json when given (computed on the reference SQLite
run); otherwise gold SQL is executed on the same engine as the predictions.
Writes scored.jsonl next to the trajectories with a 'correct' field.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rr.db import db_path, open_backend  # noqa: E402
from rr.normalize import result_key  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True, help="run directory with trajectories.jsonl")
    p.add_argument("--db-dir", required=True)
    p.add_argument("--engine", default="duckdb", choices=["duckdb", "sqlite"])
    p.add_argument("--parity", default=None)
    p.add_argument("--timeout", type=float, default=120)
    args = p.parse_args()

    parity = json.load(open(args.parity, encoding="utf-8")) if args.parity else {}
    recs = [json.loads(line) for line in open(os.path.join(args.run, "trajectories.jsonl"), encoding="utf-8")]
    backends = {}
    n_ok = 0
    with open(os.path.join(args.run, "scored.jsonl"), "w", encoding="utf-8", newline="\n") as out:
        for r in recs:
            if "online_score" in r:
                # evolving-database run: the answer was scored against the database as it was
                # when the question was asked; the original file is the wrong state now
                o = r["online_score"]
                r["correct"], r["correct_strict"], r["pred_error"] = o["correct"], o["correct_strict"], o["pred_error"]
                n_ok += r["correct"]
                out.write(json.dumps(r, default=str) + "\n")
                continue
            db = r["db_id"]
            if db not in backends:
                backends[db] = open_backend(args.engine, db_path(args.engine, args.db_dir, db))
            be = backends[db]
            gk = parity.get(str(r["question_id"]), {}).get("key")
            if gk is None:
                g = be.execute(r["gold_sql"], timeout_s=args.timeout)
                gk = None if g.error else result_key(g.rows)[0]
            correct, strict, err = False, False, None
            if r["pred_sql"]:
                x = be.execute(r["pred_sql"], timeout_s=args.timeout)
                if x.error:
                    err = x.error
                else:
                    strict = correct = gk is not None and result_key(x.rows)[0] == gk
                    if not correct and x.rows:
                        # float tolerance (6 significant digits) against gold run on this engine;
                        # gold_sql_target passed the SQLite/DuckDB parity check
                        gsql = parity.get(str(r["question_id"]), {}).get("gold_sql_target") or r["gold_sql"]
                        g = be.execute(gsql, timeout_s=args.timeout)
                        # only if gold on this engine reproduces the stored gold exactly (excludes
                        # tie-order cases such as q251, where DuckDB's gold row differs)
                        correct = not g.error and (gk is None or result_key(g.rows)[0] == gk) and \
                            result_key(x.rows, float_sig=6)[0] == result_key(g.rows, float_sig=6)[0]
            r["correct"], r["correct_strict"], r["pred_error"] = correct, strict, err
            n_ok += correct
            out.write(json.dumps(r, default=str) + "\n")
    print(f"EX = {n_ok}/{len(recs)} = {n_ok / max(1, len(recs)):.3f}")


if __name__ == "__main__":
    main()
