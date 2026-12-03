#!/usr/bin/env python3
"""Build the question set for the final load test (Dec 2026): BIRD dev questions that pass
parity (gold SQL gives the same result on SQLite and DuckDB) and are in NONE of the --exclude
files. With --exclude bird_meta/subset.json bird_meta/fresh_v7.json this leaves 628 questions
that no earlier run used and that the pre-registered v7 confirmation does not use either, so the
load test produces no model output on v7's questions. BIRD order within each database;
split="fresh"; gold_sql_target from parity.json.

  python scripts/make_fresh.py --tasks bird/tasks.json --parity bird/parity.json \
      --exclude bird_meta/subset.json bird_meta/fresh_v7.json --out bird/fresh_load.json
(--tasks can also be BIRD's own dev.json, from dev.zip.)
"""
import argparse
import json
from collections import Counter


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True)
    p.add_argument("--parity", required=True)
    p.add_argument("--exclude", nargs="+", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    raw = json.load(open(a.tasks, encoding="utf-8"))
    tasks = [{"question_id": r.get("question_id", i), "db_id": r["db_id"], "question": r["question"],
              "evidence": r.get("evidence", ""), "gold_sql": r.get("gold_sql") or r.get("SQL"),
              "difficulty": r.get("difficulty")} for i, r in enumerate(raw)]
    parity = json.load(open(a.parity, encoding="utf-8"))
    used = set()
    for f in a.exclude:
        used |= {t["question_id"] for t in json.load(open(f, encoding="utf-8"))}
    out = []
    for t in tasks:
        par = parity.get(str(t["question_id"]), {})
        if par.get("status", "").startswith("match") and t["question_id"] not in used:
            out.append(dict(t, gold_sql_target=par["gold_sql_target"], split="fresh"))
    out.sort(key=lambda t: (t["db_id"], t["question_id"]))
    assert not used & {t["question_id"] for t in out}
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1)
    print(f"load-test set: {len(out)} questions, none in {', '.join(a.exclude)}")
    print("per database:", dict(sorted(Counter(t["db_id"] for t in out).items())))


if __name__ == "__main__":
    main()
