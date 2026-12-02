#!/usr/bin/env python3
"""Change stream for CONCURRENT evolving-database runs (scripts/run_concurrent_txn.py).

Same changes as scripts/make_change_stream.py (recode / rename / delete, each checked on a
scratch copy, gold rewritten), with one difference: with 8 agents any question on a database
can run at any version, so every change is checked against, and rewrites the gold of, EVERY
question on the database (not only the later ones). Overrides are cumulative: the gold of
question q at version v is the latest override for q among changes 1..v
(VersionCoordinator.gold_at), and every such gold is executed after the change.

Each change gets 'trigger_pos': it is applied by the change applier once that many questions on
the database have started (agents keep working on the in-flight ones while it lands).

Usage:
  python scripts/make_concurrent_change_stream.py --tasks bird/subset.json --db-dir bird/duckdb \
      --split heldout --dbs codebase_community,card_games,formula_1 --period 4 --seed 0 \
      --out bird/changes_conc_v1.json
"""
import argparse
import json
import os
import random
import shutil
import sys
import tempfile
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import make_change_stream as mcs  # noqa: E402
from rr.db import DuckDBBackend  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--db-dir", required=True)
    ap.add_argument("--split", default="heldout")
    ap.add_argument("--dbs", default=None)
    ap.add_argument("--period", type=int, default=4, help="one change per `period` questions started")
    ap.add_argument("--first", type=int, default=3)
    ap.add_argument("--kinds", default="recode,rename,delete")
    ap.add_argument("--max-distinct", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    kinds = a.kinds.split(",")
    with open(a.tasks, encoding="utf-8") as f:
        tasks = [t for t in json.load(f) if a.split == "all" or t.get("split") == a.split]
    by_db = OrderedDict()
    for t in tasks:
        t.setdefault("gold_sql", t.get("SQL"))
        by_db.setdefault(t["db_id"], []).append(t)
    if a.dbs:
        by_db = OrderedDict((d, by_db[d]) for d in a.dbs.split(",") if d in by_db)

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
                schema = mcs.schema_of(be)
                uses = {}
                for t in qs:  # every question, not only later ones
                    try:
                        _, refs = mcs.column_refs(gold[t["question_id"]], schema)
                    except Exception:  # noqa: BLE001
                        continue
                    for _, tl, cl in refs:
                        uses.setdefault((tl, cl), set()).add(t["question_id"])
                # prefer columns of questions near the trigger (in flight or about to start)
                near = {t["question_id"] for t in qs[max(0, pos - 8): pos + 8]}
                cands = sorted(uses, key=lambda k: k)
                rng.shuffle(cands)
                cands.sort(key=lambda k: (-len(uses[k] & near), -len(uses[k])))
                order = kinds[:]
                rng.shuffle(order)
                made = None
                for kind in order:
                    for (tl, cl) in cands:
                        if (kind, tl, cl) in used:
                            continue
                        made = mcs.try_change(kind, be, schema, tl, cl, qs, gold, a, db_id, pos)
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
                ch["trigger_pos"] = pos
                ch["version"] = n_made + 1
                changes.append(ch)
                n_made += 1
            report["per_db"][db_id] = {"questions": len(qs), "changes": n_made}
            be.con.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(changes, f, indent=1)
    report["n_changes"] = len(changes)
    report["by_kind"] = {k: sum(1 for c in changes if c["kind"] == k) for k in kinds}
    with open(os.path.splitext(a.out)[0] + "_report.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=1)
    print(json.dumps({k: v for k, v in report.items() if k != "skipped"}, indent=1))
    print(f"skipped positions: {len(report['skipped'])}; wrote {a.out}")


if __name__ == "__main__":
    main()
