#!/usr/bin/env python3
"""Pick a reproducible, stratified evaluation subset.

Keeps only questions whose gold SQL matches across engines (parity.json),
samples the same fraction from every (db_id, difficulty) cell, and marks a
'design' split (used while building mechanisms) and a 'heldout' split
(touched only for reported numbers). Within each database, questions keep
BIRD's order, which defines the order cross-question memory sees them.
"""
import argparse
import json
import random
from collections import defaultdict


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True)
    p.add_argument("--parity", required=True)
    p.add_argument("--n", type=int, default=400)
    p.add_argument("--design-frac", type=float, default=0.25)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", required=True)
    args = p.parse_args()

    tasks = json.load(open(args.tasks, encoding="utf-8"))
    parity = json.load(open(args.parity, encoding="utf-8"))
    ok = [t for t in tasks if parity.get(str(t["question_id"]), {}).get("status", "").startswith("match")]
    for t in ok:
        t["gold_sql_target"] = parity[str(t["question_id"])]["gold_sql_target"]
    frac = min(1.0, args.n / max(1, len(ok)))
    rng = random.Random(args.seed)
    cells = defaultdict(list)
    for t in ok:
        cells[(t["db_id"], t.get("difficulty"))].append(t)
    chosen = []
    for key in sorted(cells, key=str):
        c = cells[key]
        k = max(1, round(len(c) * frac))
        chosen.extend(rng.sample(c, min(k, len(c))))
    chosen.sort(key=lambda t: (t["db_id"], t["question_id"]))
    by_db = defaultdict(list)
    for t in chosen:
        by_db[t["db_id"]].append(t)
    for db, ts in by_db.items():
        nd = max(1, round(len(ts) * args.design_frac))
        design = set(t["question_id"] for t in rng.sample(ts, nd))
        for t in ts:
            t["split"] = "design" if t["question_id"] in design else "heldout"
    json.dump(chosen, open(args.out, "w", encoding="utf-8", newline="\n"), indent=1)
    print(f"{len(ok)}/{len(tasks)} pass parity; subset {len(chosen)} questions over {len(by_db)} dbs")


if __name__ == "__main__":
    main()
