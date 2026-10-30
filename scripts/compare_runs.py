#!/usr/bin/env python3
"""Compare runs (baseline first) on the questions they share.

Reports accuracy and per-task cost (steps, LLM calls, prompt / uncached prompt
/ completion tokens, LLM time, DB time) with paired bootstrap 95% CIs on the
difference to the first run, plus how many questions flipped correct<->wrong,
and each run's prefix-cache hit share (cached / prompt tokens, all calls).
  python scripts/compare_runs.py runs/baseline runs/error_hints runs/db_memory
"""
import argparse
import json
import os
import random
import statistics as st


def per_task(run):
    p = os.path.join(run, "scored.jsonl")
    if not os.path.exists(p):
        p = os.path.join(run, "trajectories.jsonl")
    out = {}
    for line in open(p, encoding="utf-8"):
        r = json.loads(line)
        s = r["steps"]
        pt = sum(x["llm"]["prompt_tokens"] for x in s)
        ct = sum(x["llm"]["cached_tokens"] or 0 for x in s)
        out[r["question_id"]] = {
            "cached_tok": ct,
            "cache_reported": all(x["llm"]["cached_tokens"] is not None for x in s),
            "correct": 1 if r.get("correct") else 0, "scored": "correct" in r,
            "steps": len(s), "prompt_tok": pt, "uncached_prompt_tok": pt - ct,
            "completion_tok": sum(x["llm"]["completion_tokens"] for x in s),
            "llm_s": sum(x["llm"]["latency_s"] for x in s),
            "db_s": sum(x["tool"]["db_latency_s"] for x in s),
            "split": r.get("split"),
        }
    return out


def boot_ci(diffs, n=2000, seed=0):
    rng = random.Random(seed)
    m = len(diffs)
    means = sorted(st.mean(rng.choices(diffs, k=m)) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n)]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("runs", nargs="+")
    p.add_argument("--split", default=None, help="only 'design' or 'heldout' questions")
    args = p.parse_args()
    data = {r: per_task(r) for r in args.runs}
    common = set.intersection(*(set(d) for d in data.values()))
    if args.split:
        base = data[args.runs[0]]
        common = {q for q in common if base[q]["split"] == args.split}
    common = sorted(common)
    metrics = ["correct", "steps", "prompt_tok", "uncached_prompt_tok", "completion_tok", "llm_s", "db_s"]
    base = data[args.runs[0]]
    unscored = [r for r in args.runs if not all(data[r][q]["scored"] for q in common)]
    if unscored:
        print("NOTE: not scored (run score.py first), accuracy shown as n/a: " + ", ".join(unscored) + "\n")
    print(f"{len(common)} common questions\n")
    print("| Run | " + " | ".join(metrics) + " | flips (+/-) |")
    print("|---" * (len(metrics) + 2) + "|")
    for r in args.runs:
        d = data[r]
        cells = []
        for m in metrics:
            if m == "correct" and (r in unscored or args.runs[0] in unscored):
                cells.append("n/a")
                continue
            mean = st.mean(d[q][m] for q in common)
            cell = f"{mean:.3f}" if m in ("correct", "llm_s", "db_s") else f"{mean:.1f}"
            if r != args.runs[0]:
                diffs = [d[q][m] - base[q][m] for q in common]
                lo, hi = boot_ci(diffs)
                cell += f" ({st.mean(diffs):+.2f} [{lo:+.2f},{hi:+.2f}])"
            cells.append(cell)
        flips = "-"
        if r != args.runs[0] and r not in unscored and args.runs[0] not in unscored:
            up = sum(1 for q in common if d[q]["correct"] > base[q]["correct"])
            down = sum(1 for q in common if d[q]["correct"] < base[q]["correct"])
            flips = f"+{up}/-{down}"
        print(f"| {os.path.basename(r.rstrip('/'))} | " + " | ".join(cells) + f" | {flips} |")

    print("\nPrefix-cache hit share (cached / prompt tokens, summed over common questions):")
    for r in args.runs:
        d = data[r]
        pt = sum(d[q]["prompt_tok"] for q in common)
        ct = sum(d[q]["cached_tok"] for q in common)
        missing = sum(1 for q in common if not d[q]["cache_reported"])
        note = (f"  WARNING: server did not report cached_tokens for {missing} questions; "
                "their uncached_prompt_tok equals prompt_tok") if missing else ""
        print(f"  {os.path.basename(r.rstrip('/'))}: {ct / max(1, pt):.3f}{note}")


if __name__ == "__main__":
    main()
