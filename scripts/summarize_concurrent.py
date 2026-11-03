#!/usr/bin/env python3
"""Compare scope 3 runs (run_concurrent.py outputs) side by side.

For each run: records, accuracy (if scored.jsonl exists), steps, prompt /
cached / computed prompt tokens, output tokens, cache-hit share, LLM seconds per
question, wall time, throughput, board admit/reject counts, the shadow false-fact
rate by fact kind, and vLLM metric deltas (prefix-cache hit rate over the run and
peak KV-cache usage) when metrics.jsonl has them.

  python scripts/summarize_concurrent.py runs_s3/none_n8 runs_s3/private_n8 runs_s3/shared_n8
Prints a markdown table; --out FILE also writes it.
"""
import argparse
import json
import os
import statistics as st


def load_jsonl(p):
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(ln) for ln in f if ln.strip()]


def metric_summary(rows):
    if len(rows) < 2:
        return {}
    first, last = rows[0]["m"], rows[-1]["m"]

    def total(m, needle):
        return sum(v for k, v in m.items() if needle in k and not k.endswith("_created"))

    out = {}
    for hits, queries in (("prefix_cache_hits", "prefix_cache_queries"),):
        dh = total(last, hits) - total(first, hits)
        dq = total(last, queries) - total(first, queries)
        if dq > 0:
            out["vllm_prefix_hit_rate"] = dh / dq
    usage = [v for r in rows for k, v in r["m"].items() if "cache_usage" in k]
    if usage:
        out["vllm_peak_kv_usage"] = max(usage)
        out["vllm_mean_kv_usage"] = st.mean(usage)
    return out


def summarize(run):
    scored = load_jsonl(os.path.join(run, "scored.jsonl"))
    recs = scored or load_jsonl(os.path.join(run, "trajectories.jsonl"))
    cfg = json.load(open(os.path.join(run, "config.json"), encoding="utf-8"))
    summ = json.load(open(os.path.join(run, "run_summary.json"), encoding="utf-8")) \
        if os.path.exists(os.path.join(run, "run_summary.json")) else {}
    n = len(recs)
    steps = [len(r["steps"]) for r in recs]
    pt = ct = cached = 0
    llm_s = 0.0
    for r in recs:
        for s in r["steps"]:
            l = s.get("llm") or {}
            pt += l.get("prompt_tokens") or 0
            ct += l.get("completion_tokens") or 0
            cached += l.get("cached_tokens") or 0
            llm_s += l.get("latency_s") or 0
    wall = summ.get("wall_s") or 0
    bs = summ.get("board_stats", {})
    sc, sf = bs.get("shadow_checked", {}), bs.get("shadow_false", {})
    row = {
        "run": os.path.basename(run.rstrip("/")),
        "memory": cfg.get("memory"), "agents": cfg.get("agents"), "workload": cfg.get("workload"),
        "publish": cfg.get("publish"), "verify": cfg.get("verify"),
        "n": n,
        "EX": (sum(bool(r.get("correct")) for r in recs) / n) if scored and n else None,
        "steps": st.mean(steps) if steps else 0,
        "prompt_tok": pt / max(1, n), "computed_prompt_tok": (pt - cached) / max(1, n),
        "output_tok": ct / max(1, n), "cache_hit": cached / max(1, pt),
        "llm_s_per_q": llm_s / max(1, n), "wall_s": wall,
        "q_per_min": 60 * n / wall if wall else None,
        "output_tok_per_s": ct / wall if wall else None,
        "facts_admitted": sum(bs.get("admitted", {}).values()),
        "facts_rejected": sum(bs.get("rejected", {}).values()),
        "shadow_false_rate": (sum(sf.values()) / sum(sc.values())) if sum(sc.values()) else None,
        "shadow_false_by_kind": {k: f"{sf.get(k, 0)}/{v}" for k, v in sc.items()},
    }
    row.update(metric_summary(load_jsonl(os.path.join(run, "metrics.jsonl"))))
    return row


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.3f}" if abs(v) < 10 else f"{v:.1f}"
    return str(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    rows = [summarize(r) for r in a.runs]
    cols = ["run", "memory", "agents", "workload", "publish", "verify", "n", "EX", "steps", "prompt_tok",
            "computed_prompt_tok", "output_tok", "cache_hit", "llm_s_per_q", "wall_s", "q_per_min",
            "output_tok_per_s", "facts_admitted", "facts_rejected", "shadow_false_rate",
            "vllm_prefix_hit_rate", "vllm_peak_kv_usage"]
    md = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        md.append("| " + " | ".join(fmt(r.get(c)) for c in cols) + " |")
    md.append("")
    md.append("Shadow false facts by kind (false/checked):")
    for r in rows:
        md.append(f"- {r['run']}: {r['shadow_false_by_kind']}")
    text = "\n".join(md)
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
