#!/usr/bin/env python3
"""Report for the Idea 4 scheduling benchmark (scripts/run_sched_bench.py runs).

  python scripts/analysis/sched_report.py runs_sched/* --out results/analysis/sched.md [--csv rows.csv]

Per run: policy, driver, agents, questions, makespan, throughput (questions/min), question
latency p50/p95/p99 (p95 with a bootstrap 95% CI), mean client queue per request, TTFT
estimate (client queue + server TTFT; the per-request value when the server reports it, else
the mean of vLLM's time_to_first_token histogram), prefix-cache hit share (vLLM counters
delta; per-request cached/prompt tokens as fallback), KV usage mean/max, mean waiting
requests, preemptions, GPU utilization (nvidia-smi; FakeEngine busy share otherwise),
worker idle time, accuracy (scored.jsonl, if scripts/score.py has run).

Then, per (agents, driver) group, each policy against fcfs in the same group: ratio of
makespan, throughput and p95, and paired accuracy (questions right under one and wrong under
the other, exact McNemar p-value). Accuracy should not move: scheduling changes order, not
what the model is asked (except through shared memory timing; see the design doc).
"""
import argparse
import csv
import glob
import json
import math
import os
import random
import statistics


def jl(p):
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def pct(xs, q):
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def boot_ci(xs, q, n=1000, seed=0):
    if len(xs) < 5:
        return None, None
    rng = random.Random(seed)
    vals = sorted(pct([rng.choice(xs) for _ in xs], q) for _ in range(n))
    return vals[int(0.025 * n)], vals[int(0.975 * n) - 1]


def metric_deltas(rows):
    if not rows:
        return {}
    first, last = rows[0].get("s") or {}, rows[-1].get("s") or {}
    out = {}
    for k in ("prefix_hits", "prefix_queries", "preemptions", "ttft_sum", "ttft_count", "busy_s",
              "generation_tokens", "prompt_tokens"):
        if k in last:
            out[k] = last[k] - first.get(k, 0.0)
    kv = [r["s"]["kv_usage"] for r in rows if "kv_usage" in (r.get("s") or {})]
    wt = [r["s"]["waiting"] for r in rows if "waiting" in (r.get("s") or {})]
    rn = [r["s"]["running"] for r in rows if "running" in (r.get("s") or {})]
    if kv:
        out["kv_mean"], out["kv_max"] = statistics.mean(kv), max(kv)
    if wt:
        out["waiting_mean"] = statistics.mean(wt)
    if rn:
        out["running_mean"] = statistics.mean(rn)
    return out


def gpu_util(path):
    if not os.path.exists(path):
        return None
    vals = []
    with open(path, encoding="utf-8") as f:
        for ln in f.readlines()[1:]:
            parts = [x.strip() for x in ln.split(",")]
            if len(parts) >= 2:
                try:
                    vals.append(float(parts[1]))
                except ValueError:
                    pass
    return statistics.mean(vals) / 100.0 if vals else None


def summarize(run):
    with open(os.path.join(run, "config.json"), encoding="utf-8") as fh:
        cfg = json.load(fh)
    with open(os.path.join(run, "run_summary.json"), encoding="utf-8") as fh:
        summ = json.load(fh)
    qs = [q for q in jl(os.path.join(run, "questions.jsonl")) if q.get("status") != "harness_error"]
    reqs = jl(os.path.join(run, "requests.jsonl"))
    md = metric_deltas(jl(os.path.join(run, "metrics.jsonl")))
    scored = jl(os.path.join(run, "scored.jsonl"))
    lat = [q["latency_s"] for q in qs]
    makespan = summ.get("makespan_s")
    srv_ttft = (md["ttft_sum"] / md["ttft_count"]) if md.get("ttft_count") else None
    ttft = []
    for r in reqs:
        if r.get("error"):
            continue
        t = r.get("ttft_s")
        if t is None and srv_ttft is not None:
            t = srv_ttft
        if t is not None:
            ttft.append((r.get("queue_s") or 0.0) + t)
    if md.get("prefix_queries"):
        hit = md["prefix_hits"] / md["prefix_queries"]
    else:
        pt = sum(r.get("prompt_tokens") or 0 for r in reqs)
        hit = (sum(r.get("cached_tokens") or 0 for r in reqs) / pt) if pt else None
    gu = gpu_util(os.path.join(run, "gpu.csv"))
    gu_src = "nvidia-smi"
    if gu is None and md.get("busy_s") and makespan:
        gu, gu_src = min(1.0, md["busy_s"] / makespan), "fake-busy"
    lo, hi = boot_ci(lat, 0.95)
    acc = {str(s["question_id"]): bool(s.get("correct")) for s in scored}
    return {
        "run": os.path.basename(run.rstrip("/\\")), "policy": cfg.get("policy"), "driver": cfg.get("driver"),
        "agents": cfg.get("agents"), "questions": len(lat), "makespan_s": makespan,
        "thr_q_min": (60 * len(lat) / makespan) if makespan else None,
        "p50": pct(lat, .5), "p95": pct(lat, .95), "p95_lo": lo, "p95_hi": hi, "p99": pct(lat, .99),
        "queue_mean": statistics.mean([r.get("queue_s") or 0 for r in reqs]) if reqs else None,
        "ttft_mean": statistics.mean(ttft) if ttft else None, "ttft_p95": pct(ttft, .95),
        "prefix_hit": hit, "kv_mean": md.get("kv_mean"), "kv_max": md.get("kv_max"),
        "waiting_mean": md.get("waiting_mean"), "preemptions": md.get("preemptions"),
        "gpu_util": gu, "gpu_src": gu_src if gu is not None else None,
        "idle_s": summ.get("worker_idle_s"), "hot_share": (summ["dispatcher"]["hot_admits"] / summ["dispatcher"]["admitted"])
        if summ.get("dispatcher", {}).get("admitted") else None,
        "acc": (sum(acc.values()) / len(acc)) if acc else None, "_acc": acc,
        "deadline_met": (sum(1 for q in qs if q.get("deadline_met")) / len(qs))
        if qs and any(q.get("deadline_met") is not None for q in qs) else None,
    }


def mcnemar(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def f(v, d=2, pctv=False):
    if v is None:
        return "-"
    if pctv:
        return f"{100 * v:.1f}%"
    return f"{v:.{d}f}" if isinstance(v, float) else str(v)


COLS = ["run", "policy", "driver", "agents", "questions", "makespan_s", "thr_q_min", "p50", "p95", "p99",
        "queue_mean", "ttft_mean", "prefix_hit", "kv_mean", "kv_max", "waiting_mean", "preemptions",
        "gpu_util", "idle_s", "hot_share", "acc", "deadline_met"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", default=None)
    ap.add_argument("--csv", default=None)
    a = ap.parse_args(argv)
    runs = []
    for pat in a.runs:
        for r in sorted(glob.glob(pat)) or [pat]:
            if os.path.exists(os.path.join(r, "run_summary.json")):
                runs.append(summarize(r))
    runs.sort(key=lambda r: (r["agents"] or 0, r["driver"] or "", r["policy"] or ""))
    L = ["# Scheduling benchmark (Idea 4)", "",
         "Latency = question arrival to answer. TTFT est. = client queue + server time to first token. "
         "Prefix hit = cached / prompt tokens (vLLM counters). GPU util: nvidia-smi mean, or FakeEngine "
         "busy share for dry runs (not a GPU number).", "",
         "| Run | Policy | Driver | N | Q | Makespan s | Q/min | p50 s | p95 s [95% CI] | p99 s | Queue/req s "
         "| TTFT est s | Prefix hit | KV mean/max | Waiting | Preempt | GPU util | Idle s | Hot admits | EX | SLO met |",
         "|" + "---|" * 21]
    for r in runs:
        ci = f" [{f(r['p95_lo'], 1)}, {f(r['p95_hi'], 1)}]" if r["p95_lo"] is not None else ""
        L.append(f"| {r['run']} | {r['policy']} | {r['driver']} | {r['agents']} | {r['questions']} | {f(r['makespan_s'], 1)} "
                 f"| {f(r['thr_q_min'])} | {f(r['p50'], 1)} | {f(r['p95'], 1)}{ci} | {f(r['p99'], 1)} | {f(r['queue_mean'])} "
                 f"| {f(r['ttft_mean'])} | {f(r['prefix_hit'], pctv=True)} | {f(r['kv_mean'], pctv=True)}/{f(r['kv_max'], pctv=True)} "
                 f"| {f(r['waiting_mean'], 1)} | {f(r['preemptions'], 0)} | {f(r['gpu_util'], pctv=True)} | {f(r['idle_s'], 0)} "
                 f"| {f(r['hot_share'], pctv=True)} | {f(r['acc'], pctv=True)} | {f(r['deadline_met'], pctv=True)} |")
    L += ["", "## Against FCFS in the same (agents, driver) group", "",
          "| N | Driver | Policy | Makespan x | Q/min x | p95 x | p99 x | EX diff (pp) | right only here / only FCFS | McNemar p |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    groups = {}
    for r in runs:
        groups.setdefault((r["agents"], r["driver"]), []).append(r)
    # the barrier/FCFS run at the same N is the "today" reference for the steal driver too
    for (n, drv), rs in groups.items():
        base = next((x for x in rs if x["policy"] == "fcfs"), None)
        if base is None:
            base = next((x for x in groups.get((n, "barrier"), []) if x["policy"] == "fcfs"), None)
        if base is None:
            continue
        for r in rs:
            if r is base:
                continue
            ratio = lambda k: (r[k] / base[k]) if (r[k] and base[k]) else None  # noqa: E731
            common = set(r["_acc"]) & set(base["_acc"])
            b = sum(1 for q in common if r["_acc"][q] and not base["_acc"][q])
            c = sum(1 for q in common if base["_acc"][q] and not r["_acc"][q])
            dacc = (100 * (b - c) / len(common)) if common else None
            L.append(f"| {n} | {drv} | {r['policy']} (vs {base['run']}) | {f(ratio('makespan_s'))} | {f(ratio('thr_q_min'))} "
                     f"| {f(ratio('p95'))} | {f(ratio('p99'))} | {f(dacc, 1)} | {b} / {c} | "
                     f"{f(mcnemar(b, c), 3) if common else '-'} |")
    L += ["", "## Against today's setup (fcfs + per-database barrier) at the same N", "",
          "| N | Run | Makespan x | Q/min x | p50 x | p95 x | Worker idle s (today -> this) |",
          "|---|---|---|---|---|---|---|"]
    for r in runs:
        today = next((x for x in groups.get((r["agents"], "barrier"), []) if x["policy"] == "fcfs"), None)
        if today is None or r is today:
            continue
        ratio = lambda k: (r[k] / today[k]) if (r[k] and today[k]) else None  # noqa: E731
        L.append(f"| {r['agents']} | {r['run']} | {f(ratio('makespan_s'))} | {f(ratio('thr_q_min'))} | {f(ratio('p50'))} "
                 f"| {f(ratio('p95'))} | {f(today['idle_s'], 0)} -> {f(r['idle_s'], 0)} |")
    text = "\n".join(L) + "\n"
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8", newline="\n") as fo:
            fo.write(text)
    print(text)
    if a.csv:
        with open(a.csv, "w", encoding="utf-8", newline="") as fo:
            w = csv.DictWriter(fo, fieldnames=COLS, extrasaction="ignore")
            w.writeheader()
            for r in runs:
                w.writerow(r)


if __name__ == "__main__":
    main()
