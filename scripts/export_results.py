#!/usr/bin/env python3
"""Export a compact copy of finished runs for plotting and statistics elsewhere.

Finds every run folder (one holding trajectories.jsonl) under the given roots and
writes, into OUT:
  per_question.csv  one row per record: run, root, question_id, db_id, split,
                    agent, correct, scored, steps, prompt / cached / uncached /
                    completion tokens, llm_s, db_s
  meta/<root>__<run>__<file>  small summary files (run_summary.json, config.json,
                    summary.md, sql_reuse/summary.json, board_log.jsonl) when present
No trajectories or prompts are copied, so OUT stays small (board logs hold
only fact events, a few hundred lines per run).
  python scripts/export_results.py ref runs_v3 runs_scope3 runs_scope3_all --out midterm_data
"""
import argparse
import csv
import json
import os
import shutil

META = ["board_log.jsonl", "run_summary.json", "config.json", "summary.md", "sql_reuse/summary.json",
        "sql_reuse/summary.md"]


def records(run):
    p = os.path.join(run, "scored.jsonl")
    if not os.path.exists(p):
        p = os.path.join(run, "trajectories.jsonl")
    with open(p, encoding="utf-8") as f:
        for ln in f:
            if ln.strip():
                yield json.loads(ln)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--out", default="midterm_data")
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, "meta"), exist_ok=True)
    cols = ["run", "root", "question_id", "db_id", "split", "agent", "correct", "scored",
            "steps", "prompt_tok", "cached_tok", "uncached_prompt_tok", "completion_tok",
            "llm_s", "db_s"]
    n_runs = n_rows = 0
    with open(os.path.join(a.out, "per_question.csv"), "w", newline="") as fo:
        w = csv.writer(fo)
        w.writerow(cols)
        for root in a.roots:
            if not os.path.isdir(root):
                print("skip (missing):", root)
                continue
            for name in sorted(os.listdir(root)):
                run = os.path.join(root, name)
                if not os.path.exists(os.path.join(run, "trajectories.jsonl")):
                    continue
                n_runs += 1
                tag = os.path.basename(os.path.normpath(root))
                for r in records(run):
                    s = r.get("steps", [])
                    llm = [x.get("llm", {}) for x in s]
                    pt = sum(x.get("prompt_tokens") or 0 for x in llm)
                    ct = sum(x.get("cached_tokens") or 0 for x in llm)
                    w.writerow([name, tag, r.get("question_id"), r.get("db_id"), r.get("split"),
                                r.get("agent_id", r.get("agent", "")),
                                1 if r.get("correct") else 0, int("correct" in r), len(s),
                                pt, ct, pt - ct,
                                sum(x.get("completion_tokens") or 0 for x in llm),
                                round(sum(x.get("latency_s") or 0 for x in llm), 4),
                                round(sum((x.get("tool") or {}).get("db_latency_s") or 0 for x in s), 5)])
                    n_rows += 1
                for m in META:
                    src = os.path.join(run, m)
                    if os.path.exists(src):
                        shutil.copy(src, os.path.join(a.out, "meta",
                                    f"{tag}__{name}__{m.replace('/', '_')}"))
            for f in ("summary.md",):
                src = os.path.join(root, f)
                if os.path.exists(src):
                    shutil.copy(src, os.path.join(a.out, "meta", f"{os.path.basename(os.path.normpath(root))}__{f}"))
    print(f"wrote {n_rows} rows from {n_runs} runs to {a.out}/per_question.csv")


if __name__ == "__main__":
    main()
