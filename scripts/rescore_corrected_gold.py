#!/usr/bin/env python3
"""Re-score existing runs against BIRD's corrected dev gold (birdsql/bird_sql_dev_20251106).

Matching: a question of ours is kept only if the corrected release has the same
question_id and db_id AND an identical question text and evidence (whitespace-
normalized), i.e. the agent's inputs did not change. For kept questions whose
corrected SQL differs from the original (whitespace-normalized), the corrected
gold goes through the same pipeline as check_parity.py: run on the original
SQLite database for the reference result key, then on DuckDB unchanged, then
SQLGlot-transpiled (check_parity.transpile). A corrected gold that errors on
SQLite or never matches on DuckDB is dropped from the comparison (for both the
original and the corrected column, so every comparison stays paired).
Predictions (pred_sql in scored.jsonl.gz) are scored exactly as score.py does:
strict set-equality against the reference key, else 6-significant-digit float
tolerance against the DuckDB gold if that gold reproduces the reference key.
Questions whose gold is unchanged keep their stored 'correct'.

Evolving-database runs (records with online_score) are skipped: they were scored
against a database that changed during the run and ran without evidence.

  python scripts/rescore_corrected_gold.py --corrected <dir>/dev_20251106.json \
      --sqlite-dir ../BIRD/dev_20240627/dev_databases --db-dir ../bird_duckdb/duckdb \
      --out results/analysis/corrected_gold
"""
import argparse
import glob
import gzip
import json
import math
import os
import random
import re
import statistics as st
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
from rr.db import db_path, open_backend  # noqa: E402
from rr.normalize import result_key  # noqa: E402
from check_parity import transpile  # noqa: E402

# Headline comparisons from results.md / audit_and_roadmap.md (A vs B; a list is averaged per question).
COMPARISONS = [
    ("UGT vs baseline (o0)", ["v5_ugt_ngram"], ["v5_baseline"]),
    ("UGT vs baseline (3-order mean)", ["v5_ugt_ngram"], ["v5_baseline", "v5_baseline_o1", "v5_baseline_o2"]),
    ("UGT vs mem_ngram (gating increment)", ["v5_ugt_ngram"], ["v5_mem_ngram"]),
    ("mem_ngram vs baseline (o0)", ["v5_mem_ngram"], ["v5_baseline"]),
    ("combo_ngram vs baseline (o0)", ["v5_combo_ngram"], ["v5_baseline"]),
    ("nothink_mem_ngram vs baseline (o0)", ["v5_nothink_mem_ngram"], ["v5_baseline"]),
    ("nothink_mem_ngram vs baseline (3-order mean)", ["v5_nothink_mem_ngram"],
     ["v5_baseline", "v5_baseline_o1", "v5_baseline_o2"]),
    ("nothink_mem_ngram vs combo_ngram (2-order mean)", ["v5_nothink_mem_ngram"],
     ["v5_combo_ngram", "v5_combo_ngram_o1"]),
    ("ugt_echo_ngram (3 orders) vs combo_ngram (2 orders)",
     ["v5_ugt_echo_ngram", "v5_ugt_echo_ngram_o1", "v5_ugt_echo_ngram_o2"], ["v5_combo_ngram", "v5_combo_ngram_o1"]),
    ("v4 combo_ngram vs v4 baseline_ngram", ["v4_combo_ngram"], ["v4_baseline_ngram"]),
    ("v4 no_thoughts_ngram vs v4 baseline_ngram", ["v4_no_thoughts_ngram"], ["v4_baseline_ngram"]),
    ("v4 combo vs v4 baseline", ["v4_combo"], ["v4_baseline"]),
]


def norm(s):
    return re.sub(r"\s+", " ", (s or "").strip())


def load_corrected(path):
    raw = open(path, encoding="utf-8").read().strip()
    try:
        rows = json.loads(raw)
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    return {int(r["question_id"]): r for r in rows}


def load_run(path):
    out = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            out[int(r["question_id"])] = r
    return out


def boot_ci(diffs, n=2000, seed=0):
    rng = random.Random(seed)
    m = len(diffs)
    means = sorted(st.mean(rng.choices(diffs, k=m)) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n)]


def cluster_boot_ci(diffs_by_db, n=2000, seed=0):
    rng = random.Random(seed)
    dbs = sorted(diffs_by_db)
    means = []
    for _ in range(n):
        pick = rng.choices(dbs, k=len(dbs))
        xs = [d for db in pick for d in diffs_by_db[db]]
        means.append(st.mean(xs))
    means.sort()
    return means[int(0.025 * n)], means[int(0.975 * n)]


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, p)


class Scorer:
    """score.py's rule, with executions cached across runs (many runs share predictions)."""

    def __init__(self, db_dir, timeout):
        self.db_dir, self.timeout = db_dir, timeout
        self.backends, self.cache = {}, {}

    def run(self, db, sql):
        k = (db, sql)
        if k not in self.cache:
            if db not in self.backends:
                self.backends[db] = open_backend("duckdb", db_path("duckdb", self.db_dir, db))
            x = self.backends[db].execute(sql, timeout_s=self.timeout)
            self.cache[k] = (x.error, None if x.error else x.rows)
        return self.cache[k]

    def correct(self, db, pred_sql, gold_key, gold_sql_target):
        if not pred_sql:
            return False
        err, rows = self.run(db, pred_sql)
        if err:
            return False
        if gold_key is not None and result_key(rows)[0] == gold_key:
            return True
        if not rows:
            return False
        gerr, grows = self.run(db, gold_sql_target)
        return (not gerr and (gold_key is None or result_key(grows)[0] == gold_key)
                and result_key(rows, float_sig=6)[0] == result_key(grows, float_sig=6)[0])


def corrected_parity(c, sqlite_dir, scorer, timeout):
    """check_parity.py's per-question logic for one corrected gold SQL."""
    ref = open_backend("sqlite", db_path("sqlite", sqlite_dir, c["db_id"]))
    r = ref.execute(c["SQL"], timeout_s=timeout)
    if r.error:
        return {"status": "sqlite_error", "error": r.error}
    key = result_key(r.rows)[0]
    err, rows = scorer.run(c["db_id"], c["SQL"])
    if not err and result_key(rows)[0] == key:
        return {"status": "match_raw", "key": key, "gold_sql_target": c["SQL"]}
    t = transpile(c["SQL"])
    if t:
        e2, rows2 = scorer.run(c["db_id"], t)
        if not e2 and result_key(rows2)[0] == key:
            return {"status": "match_transpiled", "key": key, "gold_sql_target": t}
    return {"status": "target_error" if err else "mismatch", "error": err}


def fmt_pct(x):
    return f"{100 * x:.1f}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--corrected", required=True, help="dev_20251106 json from birdsql/bird_sql_dev_20251106")
    p.add_argument("--subset", default="bird_meta/subset.json")
    p.add_argument("--parity", default="bird_meta/parity.json")
    p.add_argument("--sqlite-dir", required=True, help="original BIRD dev_databases")
    p.add_argument("--db-dir", required=True, help="DuckDB copies (prepare_bird.py)")
    p.add_argument("--runs", nargs="*", default=None, help="run dirs (default results/v4/* results/v5/*)")
    p.add_argument("--timeout", type=float, default=120)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    os.makedirs(args.out, exist_ok=True)

    corr = load_corrected(args.corrected)
    subset = json.load(open(args.subset, encoding="utf-8"))
    parity = json.load(open(args.parity, encoding="utf-8"))
    scorer = Scorer(args.db_dir, args.timeout)

    # 1. match questions
    match = {}
    reasons = Counter()
    for t in subset:
        q = int(t["question_id"])
        c = corr.get(q)
        if c is None or c["db_id"] != t["db_id"]:
            reasons["no id/db match"] += 1
            continue
        same_q = norm(c["question"]) == norm(t["question"])
        same_e = norm(c.get("evidence")) == norm(t.get("evidence"))
        if not (same_q and same_e):
            reasons["question changed" if not same_q and same_e else
                    "evidence changed" if same_q else "question and evidence changed"] += 1
            continue
        reasons["inputs identical"] += 1
        match[q] = {"db_id": t["db_id"], "split": t["split"], "difficulty": t["difficulty"],
                    "gold_changed": norm(c["SQL"]) != norm(t["gold_sql"]), "corrected_sql": c["SQL"]}

    # 2. corrected gold through the parity pipeline
    pstat = Counter()
    for q, m in match.items():
        if not m["gold_changed"]:
            m["status"] = "unchanged"
            continue
        r = corrected_parity({"db_id": m["db_id"], "SQL": m["corrected_sql"]}, args.sqlite_dir, scorer, args.timeout)
        m.update(status=r["status"], key=r.get("key"), gold_sql_target=r.get("gold_sql_target"),
                 error=r.get("error"))
        pstat[r["status"]] += 1
    usable = {q for q, m in match.items() if m["status"] in ("unchanged", "match_raw", "match_transpiled")}
    changed = sorted(q for q in usable if match[q]["gold_changed"])

    # 3. re-score runs
    runs = args.runs or sorted(glob.glob("results/v4/*/") + glob.glob("results/v5/*/"))
    table, per_run, skipped = [], {}, []
    for rd in runs:
        name = os.path.basename(rd.rstrip("/\\"))
        f = os.path.join(rd, "scored.jsonl.gz")
        if not os.path.exists(f):
            continue
        recs = load_run(f)
        if any("online_score" in r for r in recs.values()):
            skipped.append(f"{name} (evolving database, no evidence)")
            continue
        qs = [q for q in usable if q in recs]
        if not qs:
            skipped.append(f"{name} (no matched questions)")
            continue
        res = {}
        verify_bad = 0
        for q in qs:
            r = recs[q]
            orig = bool(r["correct"])
            if match[q]["gold_changed"]:
                pe = parity[str(q)]
                # sanity: our scorer under the ORIGINAL gold must reproduce the stored label
                if scorer.correct(r["db_id"], r["pred_sql"], pe["key"], pe["gold_sql_target"]) != orig:
                    verify_bad += 1
                new = scorer.correct(r["db_id"], r["pred_sql"], match[q]["key"], match[q]["gold_sql_target"])
            else:
                new = orig
            res[q] = (int(orig), int(new))
        per_run[name] = res
        row = {"run": name, "verify_mismatch": verify_bad}
        for split in ("all", "heldout"):
            sel = [q for q in res if split == "all" or match[q]["split"] == "heldout"]
            o = sum(res[q][0] for q in sel) / max(1, len(sel))
            n = sum(res[q][1] for q in sel) / max(1, len(sel))
            row[split] = (len(sel), o, n)
        chg = [q for q in res if match[q]["gold_changed"]]
        row["changed"] = (len(chg), sum(res[q][0] for q in chg), sum(res[q][1] for q in chg))
        table.append(row)
        print(f"{name}: heldout {row['heldout'][1]:.3f} -> {row['heldout'][2]:.3f}"
              f" (n={row['heldout'][0]}), verify mismatches {verify_bad}", file=sys.stderr)

    # 4. headline comparisons on the matched heldout questions
    comp_rows = []
    for label, A, B in COMPARISONS:
        if not all(r in per_run for r in A + B):
            comp_rows.append((label, None))
            continue
        qs = sorted(set.intersection(*(set(per_run[r]) for r in A + B)))
        qs = [q for q in qs if match[q]["split"] == "heldout"]
        out = {}
        for gi, gname in ((0, "original"), (1, "corrected")):
            a = {q: st.mean(per_run[r][q][gi] for r in A) for q in qs}
            b = {q: st.mean(per_run[r][q][gi] for r in B) for q in qs}
            diffs = [a[q] - b[q] for q in qs]
            by_db = defaultdict(list)
            for q in qs:
                by_db[match[q]["db_id"]].append(a[q] - b[q])
            lo, hi = boot_ci(diffs)
            clo, chi = cluster_boot_ci(by_db)
            mc = None
            if len(A) == 1 and len(B) == 1:
                bb = sum(1 for q in qs if a[q] > b[q])
                cc = sum(1 for q in qs if a[q] < b[q])
                mc = (bb, cc, mcnemar_exact(bb, cc))
            out[gname] = {"d": st.mean(diffs), "ci": (lo, hi), "cci": (clo, chi), "mc": mc}
        o, c = out["original"], out["corrected"]
        verdict = []
        if (o["d"] > 0) != (c["d"] > 0) and abs(o["d"]) > 1e-9:
            verdict.append("SIGN FLIPS")
        if (o["ci"][0] > 0) != (c["ci"][0] > 0) or (o["ci"][1] < 0) != (c["ci"][1] < 0):
            verdict.append("paired-CI significance changes")
        if (o["cci"][0] > 0) != (c["cci"][0] > 0) or (o["cci"][1] < 0) != (c["cci"][1] < 0):
            verdict.append("cluster-CI significance changes")
        comp_rows.append((label, {"n": len(qs), **out, "verdict": "; ".join(verdict) or "unchanged"}))

    # 5. write outputs
    with open(os.path.join(args.out, "matched_questions.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({str(q): {k: v for k, v in m.items() if k != "key"} for q, m in sorted(match.items())},
                  f, indent=1, default=str)
    with open(os.path.join(args.out, "per_run.csv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("run,n_all,ex_orig_all,ex_corr_all,n_heldout,ex_orig_heldout,ex_corr_heldout,"
                "n_changed,correct_orig_changed,correct_corr_changed,verify_mismatch\n")
        for r in table:
            f.write(",".join(str(x) for x in [r["run"], *r["all"], *r["heldout"], *r["changed"],
                                              r["verify_mismatch"]]) + "\n")

    n_ho = sum(1 for q in usable if match[q]["split"] == "heldout")
    n_ho_chg = sum(1 for q in changed if match[q]["split"] == "heldout")
    L = []
    L.append("# Re-scoring existing runs on BIRD's corrected dev gold (dev_20251106)\n")
    L.append("Generated by `scripts/rescore_corrected_gold.py`. Source: Hugging Face dataset "
             "`birdsql/bird_sql_dev_20251106`, file `data/dev_20251106-00000-of-00001.json` "
             "(1,534 rows, question_ids aligned with dev_20240627). Executed on the local DuckDB copies of the "
             "**original** dev_20240627 databases; reference result keys from the original SQLite files.\n")
    L.append("## Matching\n")
    L.append(f"Of the {len(subset)} questions in `bird_meta/subset.json`:\n")
    for k, v in reasons.most_common():
        L.append(f"- {k}: {v}")
    L.append(f"\nOf the {len(match)} with identical inputs (question + evidence, whitespace-normalized), "
             f"{sum(1 for m in match.values() if m['gold_changed'])} have a changed gold SQL. "
             f"Corrected-gold parity (SQLite vs DuckDB, check_parity logic): {dict(pstat)}. "
             f"Corrected gold that fails parity is dropped.\n")
    L.append(f"**Usable matched questions: {len(usable)} ({n_ho} heldout), of which {len(changed)} "
             f"({n_ho_chg} heldout) have a different gold.** For the rest, original and corrected labels are "
             "identical by construction.\n")
    L.append("Scorer check: for every changed-gold question, our re-implementation of score.py under the "
             "original gold reproduces the stored label in "
             f"{'every run' if all(r['verify_mismatch'] == 0 for r in table) else 'all but the runs flagged below'}.\n")
    L.append("## Per-run EX, original vs corrected gold (matched questions)\n")
    L.append("| Run | n (all) | EX orig | EX corr | Δ | n (heldout) | EX orig | EX corr | Δ | changed-gold correct orig→corr | scorer check |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in table:
        na, oa, ca = r["all"]
        nh, oh, ch = r["heldout"]
        nc, co, cc = r["changed"]
        L.append(f"| {r['run']} | {na} | {fmt_pct(oa)} | {fmt_pct(ca)} | {100 * (ca - oa):+.1f} | {nh} | "
                 f"{fmt_pct(oh)} | {fmt_pct(ch)} | {100 * (ch - oh):+.1f} | {co}→{cc} of {nc} | "
                 f"{'ok' if r['verify_mismatch'] == 0 else str(r['verify_mismatch']) + ' mismatches'} |")
    if skipped:
        L.append("\nSkipped: " + "; ".join(skipped) + ".\n")
    L.append("\n## Headline comparisons on matched heldout questions\n")
    L.append("Δ in points (A − B; multi-run sides are per-question means). Paired bootstrap and "
             "database-cluster bootstrap 95% CIs (2,000 resamples, seed 0); exact McNemar for single-run pairs "
             "(uncorrected; descriptive only).\n")
    L.append("| Comparison | n | orig Δ [paired CI] {cluster CI} McNemar | corrected Δ [paired CI] {cluster CI} McNemar | change |")
    L.append("|---|---|---|---|---|")

    def cell(x):
        s = f"{100 * x['d']:+.1f} [{100 * x['ci'][0]:+.1f}, {100 * x['ci'][1]:+.1f}] " \
            f"{{{100 * x['cci'][0]:+.1f}, {100 * x['cci'][1]:+.1f}}}"
        if x["mc"]:
            s += f" +{x['mc'][0]}/−{x['mc'][1]} p={x['mc'][2]:.3g}"
        return s
    for label, r in comp_rows:
        if r is None:
            L.append(f"| {label} | – | runs missing | | |")
            continue
        L.append(f"| {label} | {r['n']} | {cell(r['original'])} | {cell(r['corrected'])} | {r['verdict']} |")
    done = [(lab, r) for lab, r in comp_rows if r is not None]
    flips = [lab for lab, r in done if "SIGN" in r["verdict"]]
    sig = [lab for lab, r in done if "significance" in r["verdict"]]
    shift = max((abs(r["corrected"]["d"] - r["original"]["d"]) for _, r in done), default=0)
    run_shift = max((abs(r["heldout"][2] - r["heldout"][1]) for r in table if r["heldout"][0]), default=0)
    L.append("\n## Bottom line\n")
    L.append(f"- Largest per-run heldout EX change: {100 * run_shift:.1f} points; largest change in a headline Δ: "
             f"{100 * shift:.1f} points.")
    L.append(f"- Sign flips among {len(done)} headline comparisons: {len(flips)}"
             + (f" ({'; '.join(flips)})" if flips else "") + ".")
    L.append(f"- Comparisons whose CI crosses 0 under one gold but not the other: {len(sig)}"
             + (f" ({'; '.join(sig)})" if sig else "") + ". These were borderline under the original gold "
             "(a CI bound within about 1 point of 0).")
    L.append("\n## Caveats\n")
    L.append("- The corrected release states its SQL executes on the *released* databases; we execute on the "
             "original dev_20240627 databases (the ones every run used). A corrected gold that needs a changed "
             "database shows up as a SQLite error or parity failure and is dropped.")
    L.append("- Questions whose text or evidence changed are excluded entirely, so this is a robustness check on "
             f"{len(usable)}/{len(subset)} questions, not a re-evaluation on the new release.")
    L.append("- Heldout comparisons here use fewer questions than the 300-question headline tables, so CIs are wider.")
    with open(os.path.join(args.out, "REPORT.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")
    print(f"matched {len(match)}, usable {len(usable)} ({n_ho} heldout), changed gold {len(changed)}; "
          f"parity {dict(pstat)}", file=sys.stderr)


if __name__ == "__main__":
    main()
