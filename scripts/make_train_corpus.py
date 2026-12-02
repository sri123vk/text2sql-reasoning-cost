#!/usr/bin/env python3
"""Build the BIRD-train task files for the trajectory corpus (master agenda X1; docs/train_corpus.md).

Input (made by scripts/prepare_bird_train.sh on the VM):
  --tasks   tasks.json written by prepare_bird.py from BIRD's train.json (question_id = index)
  --parity  parity.json written by check_parity.py for those tasks
  --dev-json one or more files holding the BIRD dev questions (raw dev.json, or a tasks /
            subset file); used only for the leakage check

Output (--out-dir, the BIRD_DIR the agent runs read; duckdb/ sits next to it):
  subset.json      every parity-passing, leakage-free train question, BIRD order within a
                   database, split = train_design | train_calib, question_id = offset + index
  subset_k4.json   a stratified sample of train_design questions for the K = 4 sampled runs
  parity.json      parity entries re-keyed to the new question ids (scoring reads it)
  corpus_manifest.json   counts, leakage report, input checksums, the exact arguments

Leakage rules (hard: the script exits non-zero if any is violated in the output):
  1. no train db_id is a dev db_id (the 11 BIRD dev databases, plus every db_id in --dev-json);
  2. no train question whose normalized text (lower case, whitespace collapsed, trailing
     punctuation removed) equals a dev question; such questions are dropped and listed, then
     the output is re-checked;
  3. the dev file(s) must hold at least --min-dev-questions questions (default 1534), so the
     text check cannot pass silently against a partial dev list.
Near-duplicates (same bag of words as a dev question) are dropped too and reported.

Split: by DATABASE by default (--split-by db), so train_calib databases are disjoint from
train_design databases: a component fitted on train_design and calibrated on train_calib never
sees the same database (memory carries over within a database, which would break the
exchangeability that conformal calibration needs). Databases are sorted by question count and
assigned to calib in a seeded, size-stratified way so both splits get small and large databases.

Stratification: BIRD train has no difficulty labels, so each question gets a complexity bucket
from its gold SQL (joins, subqueries, set operations, grouping, ordering, CASE/IIF, window
functions): simple <= 1, moderate 2-3, challenging >= 4 points. --n samples the same fraction
from every (db_id, bucket) cell, as scripts/make_subset.py does for dev.

  python scripts/make_train_corpus.py --tasks bird_train/tasks.json --parity bird_train/parity_raw.json \
      --dev-json bird_dev_raw/dev.json --out-dir bird_train
"""
import argparse
import hashlib
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict

DEV_DB_IDS = {"california_schools", "card_games", "codebase_community", "debit_card_specializing",
              "european_football_2", "financial", "formula_1", "student_club", "superhero",
              "thrombosis_prediction", "toxicology"}


def norm(q):
    q = re.sub(r"\s+", " ", (q or "").strip().lower())
    return q.rstrip(" ?.!")


def bag(q):
    return " ".join(sorted(re.findall(r"[a-z0-9]+", (q or "").lower())))


def complexity(sql):
    s = " " + re.sub(r"\s+", " ", (sql or "").upper()) + " "
    pts = s.count(" JOIN ")
    pts += 2 * max(0, s.count("SELECT ") - 1)
    pts += 2 * sum(s.count(k) for k in (" UNION ", " INTERSECT ", " EXCEPT "))
    pts += sum(1 for k in (" GROUP BY ", " ORDER BY ", " HAVING ") if k in s)
    pts += 1 if (" CASE " in s or "IIF(" in s) else 0
    pts += 2 if " OVER (" in s or " OVER(" in s else 0
    return "simple" if pts <= 1 else ("moderate" if pts <= 3 else "challenging")


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_dev(paths):
    qs, dbs = [], set()
    for p in paths:
        data = json.load(open(p, encoding="utf-8"))
        for r in data:
            qs.append(r["question"])
            dbs.add(r["db_id"])
    return qs, dbs


def leakage(tasks, dev_norm, dev_bags, dev_dbs):
    return {"db_overlap": sorted({t["db_id"] for t in tasks} & dev_dbs),
            "text_overlap": [t["question_id"] for t in tasks if norm(t["question"]) in dev_norm],
            "bag_overlap": [t["question_id"] for t in tasks if bag(t["question"]) in dev_bags]}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", required=True)
    p.add_argument("--parity", required=True)
    p.add_argument("--dev-json", nargs="+", required=True)
    p.add_argument("--min-dev-questions", type=int, default=1534)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--n", type=int, default=None, help="cap on the corpus size (default: all)")
    p.add_argument("--calib-frac", type=float, default=0.3, help="share of questions in train_calib")
    p.add_argument("--split-by", default="db", choices=["db", "question"])
    p.add_argument("--k4-n", type=int, default=1500, help="questions in subset_k4.json (from train_design)")
    p.add_argument("--id-offset", type=int, default=1_000_000)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args(argv)

    tasks = json.load(open(a.tasks, encoding="utf-8"))
    parity = json.load(open(a.parity, encoding="utf-8"))
    dev_qs, dev_dbs = load_dev(a.dev_json)
    if len(dev_qs) < a.min_dev_questions:
        sys.exit(f"LEAKAGE CHECK NOT POSSIBLE: only {len(dev_qs)} dev questions in {a.dev_json} "
                 f"(need >= {a.min_dev_questions}); pass the full BIRD dev.json")
    dev_dbs |= DEV_DB_IDS
    dev_norm = {norm(q) for q in dev_qs}
    dev_bags = {bag(q) for q in dev_qs}

    # rule 1: database overlap is fatal before anything else
    db_over = sorted({t["db_id"] for t in tasks} & dev_dbs)
    if db_over:
        sys.exit(f"LEAKAGE: train databases overlap dev databases: {db_over}")

    status = Counter()
    ok, dropped = [], []
    for t in tasks:
        par = parity.get(str(t["question_id"]), {})
        st = par.get("status", "missing")
        status[st] += 1
        if not st.startswith("match"):
            continue
        if norm(t["question"]) in dev_norm or bag(t["question"]) in dev_bags:
            dropped.append({"index": t["question_id"], "db_id": t["db_id"], "question": t["question"],
                            "rule": "text" if norm(t["question"]) in dev_norm else "bag_of_words"})
            continue
        ok.append({"question_id": a.id_offset + int(t["question_id"]), "source_index": int(t["question_id"]),
                   "db_id": t["db_id"], "question": t["question"], "evidence": t.get("evidence", ""),
                   "gold_sql": t["gold_sql"], "gold_sql_target": par["gold_sql_target"],
                   "difficulty": t.get("difficulty") or complexity(t["gold_sql"]),
                   "difficulty_source": "bird" if t.get("difficulty") else "gold_sql_complexity"})

    rng = random.Random(a.seed)
    if a.n and a.n < len(ok):
        frac = a.n / len(ok)
        cells = defaultdict(list)
        for t in ok:
            cells[(t["db_id"], t["difficulty"])].append(t)
        ok = []
        for key in sorted(cells, key=str):
            c = cells[key]
            ok.extend(rng.sample(c, min(len(c), max(1, round(len(c) * frac)))))
    ok.sort(key=lambda t: (t["db_id"], t["question_id"]))  # BIRD order within a database

    by_db = defaultdict(list)
    for t in ok:
        by_db[t["db_id"]].append(t)
    if a.split_by == "db":
        # size-stratified: walk databases from largest to smallest in blocks; in each block put
        # databases into calib until calib holds its share of the questions seen so far
        dbs = sorted(by_db, key=lambda d: (-len(by_db[d]), d))
        calib, seen, in_calib = set(), 0, 0
        for i in range(0, len(dbs), 10):
            block = dbs[i:i + 10]
            rng.shuffle(block)
            for d in block:
                seen += len(by_db[d])
                if in_calib < a.calib_frac * seen:
                    calib.add(d)
                    in_calib += len(by_db[d])
        for t in ok:
            t["split"] = "train_calib" if t["db_id"] in calib else "train_design"
    else:
        for d, ts in by_db.items():
            pick = {t["question_id"] for t in rng.sample(ts, round(len(ts) * a.calib_frac))}
            for t in ts:
                t["split"] = "train_calib" if t["question_id"] in pick else "train_design"

    # K = 4 sampled-run subset: stratified over (db, difficulty) within train_design, BIRD order kept
    design = [t for t in ok if t["split"] == "train_design"]
    k4 = design
    if a.k4_n and a.k4_n < len(design):
        frac = a.k4_n / len(design)
        cells = defaultdict(list)
        for t in design:
            cells[(t["db_id"], t["difficulty"])].append(t)
        k4 = []
        for key in sorted(cells, key=str):
            c = cells[key]
            k4.extend(rng.sample(c, min(len(c), max(1, round(len(c) * frac)))))
        k4.sort(key=lambda t: (t["db_id"], t["question_id"]))

    # hard re-check of the OUTPUT (rules 1 and 2)
    for name, part in (("subset", ok), ("subset_k4", k4)):
        lk = leakage(part, dev_norm, dev_bags, dev_dbs)
        if lk["db_overlap"] or lk["text_overlap"] or lk["bag_overlap"]:
            sys.exit(f"LEAKAGE in {name}: {json.dumps(lk)[:500]}")
    assert all(t["question_id"] >= a.id_offset for t in ok), "train ids must not collide with dev ids"

    os.makedirs(a.out_dir, exist_ok=True)

    def dump(name, obj):
        with open(os.path.join(a.out_dir, name), "w", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, indent=1)

    dump("subset.json", ok)
    dump("subset_k4.json", k4)
    dump("parity.json", {str(t["question_id"]): parity[str(t["source_index"])] for t in ok})
    manifest = {
        "args": vars(a),
        "inputs_md5": {os.path.basename(x): md5(x) for x in [a.tasks, a.parity] + list(a.dev_json)},
        "train_questions": len(tasks), "train_databases": len({t["db_id"] for t in tasks}),
        "parity_status": dict(status),
        "dropped_leakage": dropped,
        "dev_questions_checked": len(dev_qs), "dev_databases": sorted(dev_dbs),
        "corpus_questions": len(ok), "corpus_databases": len(by_db),
        "by_split": dict(Counter(t["split"] for t in ok)),
        "databases_by_split": {s: sorted({t["db_id"] for t in ok if t["split"] == s})
                               for s in ("train_design", "train_calib")},
        "by_difficulty": dict(Counter(t["difficulty"] for t in ok)),
        "by_split_difficulty": {s: dict(Counter(t["difficulty"] for t in ok if t["split"] == s))
                                for s in ("train_design", "train_calib")},
        "k4_questions": len(k4), "k4_databases": len({t["db_id"] for t in k4}),
        "leakage_check": "passed: no dev db_id, no dev question text, no dev bag-of-words duplicate",
    }
    dump("corpus_manifest.json", manifest)
    print(json.dumps({k: manifest[k] for k in ("train_questions", "train_databases", "parity_status",
                                               "corpus_questions", "corpus_databases", "by_split",
                                               "by_difficulty", "k4_questions")}, indent=1))
    print(f"dropped for leakage: {len(dropped)}; leakage check passed")


if __name__ == "__main__":
    main()
