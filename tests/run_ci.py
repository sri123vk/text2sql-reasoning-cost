#!/usr/bin/env python3
"""Small CI benchmark: toy BIRD data + the mock LLM, CPU only, well under 2 minutes.

  python tests/run_ci.py [--keep DIR] [--skip-unit]

1. builds the toy BIRD dataset (tests/make_toy_bird.py) and converts it to DuckDB
   (scripts/prepare_bird.py) in a temporary directory;
2. runs every unit test file tests/test_*.py (each is a plain script that exits non-zero on
   failure);
3. runs scripts/run_agent.py with the mock LLM for a few conditions and scores them with
   scripts/score.py:
     none                 the baseline agent
     combo                short_thoughts+loop_stop+db_memory_prefix
     v5_ugt               short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt (with echo)
     evo_stale / evo_refresh
                          maintained_memory under a 2-change stream (value recode + column
                          rename), policies none and refresh
   and checks the outputs: record count, statuses, accuracy (the mock reads gold SQL, so the
   static conditions must score 12/12), memory facts injected after the first question of a
   database, UGT probe info, maintenance log, stale vs refreshed facts in the prompt, and
   online (per-version) scoring;
4. runs scripts/characterize.py (no plots) and scripts/analysis/failure_taxonomy.py on the
   toy runs, as smoke tests of the analysis code.

The numbers mean nothing scientifically (the mock LLM reads gold SQL); this guards the
pipeline: parsing, tools, mechanisms, memory maintenance, scoring and analysis.
Exit status 0 = all checks passed.
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = sys.executable

COMBO = "short_thoughts+loop_stop+db_memory_prefix"
UGT = "short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt"

# Tiny change stream on the toy databases (same format as bird_meta/changes_v1.json).
CHANGES = [
    {"id": "school:rename:student.major", "db_id": "school", "before_qid": 4, "kind": "rename",
     "table": "student", "column": "major", "sql": "ALTER TABLE student RENAME COLUMN major TO field",
     "touched": ["catalog", "table:student", "col:student.major"],
     "gold_overrides": {"4": "SELECT DISTINCT s.field FROM student s JOIN enrollment e ON s.student_id = e.student_id "
                             "JOIN course c ON e.course_id = c.course_id WHERE c.title = 'Genetics'"}},
    {"id": "shop:recode:customers.state", "db_id": "shop", "before_qid": 10, "kind": "recode",
     "table": "customers", "column": "state",
     "sql": "UPDATE customers SET state = CASE WHEN state = 'IL' THEN 'Illinois' ELSE state END",
     "touched": ["col:customers.state"],
     "gold_overrides": {"10": "SELECT AVG(o.amount) FROM orders o JOIN customers c ON o.cust_id = c.cust_id "
                              "WHERE c.state = 'Illinois'"}},
]

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"  [{'ok' if cond else 'FAIL'}] {name}" + (f"  ({detail})" if detail and not cond else ""))
    return cond


def sh(args, timeout=120, **kw):
    t0 = time.perf_counter()
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=ROOT, **kw)
    return p, time.perf_counter() - t0


def build_toy(tmp):
    toy, data = os.path.join(tmp, "toy"), os.path.join(tmp, "toydata")
    p, _ = sh([PY, "tests/make_toy_bird.py", toy])
    if not check("toy BIRD built", p.returncode == 0, p.stderr[-500:]):
        sys.exit(1)
    p, _ = sh([PY, "scripts/prepare_bird.py", "--bird-dir", toy, "--out-dir", data])
    ok = p.returncode == 0 and len(glob.glob(os.path.join(data, "duckdb", "*.duckdb"))) == 2
    if not check("toy BIRD converted to DuckDB", ok, p.stderr[-500:]):
        sys.exit(1)
    return os.path.join(data, "tasks.json"), os.path.join(data, "duckdb")


def unit_tests():
    for f in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        p, dt = sh([PY, f], timeout=90)
        tail = (p.stdout + p.stderr).strip().splitlines()[-3:]
        check(f"unit tests {os.path.basename(f)} ({dt:.1f} s)", p.returncode == 0, " | ".join(tail))


def run_condition(tmp, tasks, db_dir, name, mechs, extra=()):
    out = os.path.join(tmp, "runs", name)
    p, dt = sh([PY, "scripts/run_agent.py", "--tasks", tasks, "--db-dir", db_dir, "--llm", "mock",
                "--use-evidence", "--mechanisms", mechs, "--out", out, "--workers", "2",
                "--db-threads", "1", *extra])
    if not check(f"{name}: run_agent exits 0 ({dt:.1f} s)", p.returncode == 0, p.stderr[-800:]):
        return out, []
    p, _ = sh([PY, "scripts/score.py", "--run", out, "--db-dir", db_dir])
    check(f"{name}: score.py exits 0", p.returncode == 0, p.stderr[-500:])
    path = os.path.join(out, "scored.jsonl")
    recs = [json.loads(x) for x in open(path, encoding="utf-8")] if os.path.exists(path) else []
    return out, recs


def by_qid(recs):
    return {int(r["question_id"]): r for r in recs}


def static_checks(name, recs, memory):
    check(f"{name}: 12 records", len(recs) == 12, str(len(recs)))
    check(f"{name}: all submitted", all(r["status"] == "submitted" for r in recs),
          str({r["status"] for r in recs}))
    ex = sum(bool(r["correct"]) for r in recs)
    check(f"{name}: EX 12/12 (mock reads gold)", ex == 12, f"{ex}/12")
    fmt = sum(s["action"] == "format_error" for r in recs for s in r["steps"])
    check(f"{name}: no format errors", fmt == 0, str(fmt))
    if memory:
        later = [r for r in recs if int(r["order_in_db"]) > 0]
        check(f"{name}: memory facts injected after the first question of each database",
              all(r["facts_injected"] for r in later),
              str([r["question_id"] for r in later if not r["facts_injected"]]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", default=None, help="work in this directory and keep it")
    ap.add_argument("--skip-unit", action="store_true")
    a = ap.parse_args()
    t0 = time.perf_counter()
    tmp = a.keep or tempfile.mkdtemp(prefix="rr_ci_")
    os.makedirs(tmp, exist_ok=True)
    try:
        print("== data")
        tasks, db_dir = build_toy(tmp)
        if not a.skip_unit:
            print("== unit tests")
            unit_tests()

        print("== mock conditions")
        _, recs = run_condition(tmp, tasks, db_dir, "baseline", "none")
        static_checks("baseline", recs, memory=False)
        _, recs = run_condition(tmp, tasks, db_dir, "combo", COMBO)
        static_checks("combo", recs, memory=True)
        check("combo: memory block placed in the prefix",
              any("Notes about this database" in (r.get("memory_prefix") or "") for r in recs))
        _, recs = run_condition(tmp, tasks, db_dir, "v5_ugt", UGT, ["--memory-echo-chars", "2000"])
        static_checks("v5_ugt", recs, memory=True)
        n_ugt = sum(1 for r in recs for s in r["steps"] if s.get("ugt_info"))
        check("v5_ugt: uncertainty probe recorded on steps", n_ugt > 0, str(n_ugt))
        check("v5_ugt: echo entries in memory", any(str(f).startswith("echo:") for r in recs
                                                    for f in r["facts_injected"]))

        ch_path = os.path.join(tmp, "changes.json")
        with open(ch_path, "w", encoding="utf-8") as f:
            json.dump(CHANGES, f)
        evo = {}
        for pol in ("none", "refresh"):
            name = "evo_stale" if pol == "none" else "evo_refresh"
            out, recs = run_condition(tmp, tasks, db_dir, name, "maintained_memory",
                                      ["--change-stream", ch_path, "--maintain-policy", pol])
            evo[pol] = by_qid(recs)
            check(f"{name}: 12 records with online scores", len(recs) == 12 and
                  all(isinstance(r.get("online_score"), dict) for r in recs))
            applied = sorted(c for r in recs for c in r.get("changes_applied", []))
            check(f"{name}: both changes applied once", applied == sorted(c["id"] for c in CHANGES), str(applied))
            log = os.path.join(out, "maintain_log.jsonl")
            rows = [json.loads(x) for x in open(log, encoding="utf-8")] if os.path.exists(log) else []
            check(f"{name}: maintenance log has 2 entries with policy {pol}",
                  len(rows) == 2 and all(r["policy"] == pol for r in rows))
            if pol == "refresh":
                check(f"{name}: refresh rewrote at least one fact", sum(r["n_refreshed"] for r in rows) >= 1)
            v = {int(r["question_id"]): r.get("db_version") for r in recs}
            check(f"{name}: database version advances (q3: 0, q4: 1)", (v.get(3), v.get(4)) == (0, 1), str(v))
            # the mock submits the pre-change gold, so questions whose gold was rewritten are wrong
            wrong = sorted(q for q, r in evo[pol].items() if not r["correct"])
            check(f"{name}: online scoring uses the rewritten gold (q4, q10 wrong)", wrong == [4, 10], str(wrong))
        stale_p = evo["none"].get(10, {}).get("memory_prefix") or ""
        fresh_p = evo["refresh"].get(10, {}).get("memory_prefix") or ""
        check("evo: stale memory still shows the old value 'IL' at q10",
              "customers.state values" in stale_p and "Illinois" not in stale_p, stale_p[-300:])
        check("evo: refreshed memory shows the new value 'Illinois' at q10", "Illinois" in fresh_p, fresh_p[-300:])
        def student_schema(qid, pol):  # the 'student(...)' schema fact shown at question qid
            prefix = evo[pol].get(qid, {}).get("memory_prefix") or ""
            line = next((ln for ln in prefix.splitlines() if "student(" in ln), "")
            return line.split("student(", 1)[-1]

        s5, r5 = student_schema(5, "none"), student_schema(5, "refresh")
        check("evo: refreshed schema fact shows the renamed column 'field', not 'major'",
              "field" in r5 and "major" not in r5, r5)
        check("evo: stale schema fact still shows 'major'", "major" in s5 and "field" not in s5, s5)

        print("== analysis smoke tests")
        p, dt = sh([PY, "scripts/characterize.py", "--run", os.path.join(tmp, "runs", "combo")])
        check(f"characterize.py on combo ({dt:.1f} s)", p.returncode == 0, p.stderr[-500:])
        tax_out = os.path.join(tmp, "taxonomy")
        p, dt = sh([PY, "scripts/analysis/failure_taxonomy.py", "--runs",
                    *[os.path.join(tmp, "runs", n) for n in ("baseline", "combo", "v5_ugt", "evo_stale", "evo_refresh")],
                    "--db-dir", db_dir, "--no-split-filter", "--out", tax_out])
        ok = p.returncode == 0 and os.path.exists(os.path.join(tax_out, "counts.csv"))
        check(f"failure_taxonomy.py on the toy runs ({dt:.1f} s)", ok, (p.stdout + p.stderr)[-800:])
        if ok:
            rows = list(__import__("csv").DictReader(open(os.path.join(tax_out, "counts.csv"), encoding="utf-8")))
            stale = [r for r in rows if r["run"].endswith("evo_stale")]
            check("failure_taxonomy: wrong answers counted for evo_stale",
                  stale and int(stale[0]["wrong"]) == 2, str(stale[:1]))
    finally:
        if not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)

    n_fail = sum(not ok for _, ok, _ in RESULTS)
    dt = time.perf_counter() - t0
    print(f"== {len(RESULTS) - n_fail}/{len(RESULTS)} checks passed in {dt:.1f} s")
    if dt > 120:
        print("WARNING: CI benchmark took longer than its 2-minute budget")
    sys.exit(1 if n_fail else 0)


if __name__ == "__main__":
    main()
