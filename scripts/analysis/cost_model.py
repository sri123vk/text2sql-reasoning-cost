#!/usr/bin/env python3
"""C6 cost model: tokens, LLM time, a fitted latency model, $ per 1,000 questions,
and the memory break-even curve.

Outputs (results/analysis/cost/):
  per_run.csv          heldout per-question means: tokens (prompt, cached, uncached, output),
                       LLM s, wall s, steps, accuracy; makespan and $ per 1k questions
                       (GPU-hour view and token-priced API view)
  latency_fit.csv      per run: latency_s ~ a + b*output_tok + c*uncached_prompt_tok (per call)
  breakeven.csv        per memory pair: cumulative LLM-s saving by question position
  breakeven_summary.csv
  breakeven.png
  summary.json

Makespan estimates (both reported):
  sim   list scheduling of the run's databases (subset order) over 8 workers, each database
        sequential, database time = sum of its questions' wall_s. Deterministic, excludes
        vLLM start-up and scoring.
  llm   the same scheduling with database time = sum of LLM seconds only (GPU-bound view; removes
        DB-side stalls such as the v4_no_thoughts* runaway query, see results.md)
  log   interval between this run's start and the next start in the queue log (v4/v5 only);
        includes vLLM start-up (~3 min), scoring and characterization: an upper bound.
$ per 1k questions = makespan_hours / n_questions_in_run * 1000 * GPU $/hour.
"""
import argparse
import heapq
import json
import os
from collections import defaultdict

import common as C

# (memory run, reference run, label, kind) -- 'clean': memory is the only difference
PAIRS = [
    ("v3/db_memory", "v3/baseline", "v3 db_memory (text)", "clean"),
    ("v3/db_memory_prefix", "v3/baseline", "v3 db_memory_prefix (KV)", "clean"),
    ("v3/db_memory_noev", "v3/baseline_noev", "v3 db_memory, no evidence", "clean"),
    ("v4/evo_refresh", "v4/evo_nomem", "evo refresh (changing DB)", "clean"),
    ("v4/evo_stale", "v4/evo_nomem", "evo stale (changing DB)", "clean"),
    ("v4/evo_flush", "v4/evo_nomem", "evo flush (changing DB)", "clean"),
    ("v4/evo_invalidate", "v4/evo_nomem", "evo invalidate (changing DB)", "clean"),
    ("v5/v5_combo_ngram", "v5/v5_schema_combo_ngram", "v5 memory vs full-schema prefix", "clean"),
    ("v4/v4_combo", "v4/v4_baseline", "v4 combo (whole config)", "config"),
    ("v5/v5_mem_ngram", "v5/v5_baseline", "v5 mem_ngram (whole config)", "config"),
    ("v5/v5_ugt_ngram", "v5/v5_baseline", "v5 ugt_ngram (whole config)", "config"),
    ("v5/v5_nothink_mem_ngram", "v5/v5_baseline", "v5 nothink_mem_ngram (whole config)", "config"),
]


def db_order():
    subset = json.load(open(os.path.join(C.ROOT, "bird_meta", "subset.json"), encoding="utf-8"))
    return list(dict.fromkeys(t["db_id"] for t in subset))


def sim_makespan(key, workers=C.CONCURRENCY, field="wall_s"):
    per_db = defaultdict(float)
    for m in C.per_question(key).values():
        per_db[m["db"]] += m[field]
    free = [0.0] * workers
    heapq.heapify(free)
    end = 0.0
    for db in db_order():
        if db not in per_db:
            continue
        t = heapq.heappop(free) + per_db[db]
        end = max(end, t)
        heapq.heappush(free, t)
    return end, max(per_db.values())


def latency_fit(key):
    X, y = [], []
    for r in C.load(key):
        for s in r["steps"]:
            llm = s["llm"]
            unc = llm["prompt_tokens"] - (llm["cached_tokens"] or 0)
            X.append([1.0, llm["completion_tokens"], unc])
            y.append(llm["latency_s"])
    coef, r2 = C.ols(X, y)
    return {"a_s": coef[0], "b_ms_per_out_tok": coef[1] * 1000, "c_ms_per_uncached_tok": coef[2] * 1000,
            "r2": r2, "n_calls": len(y)}


def run_table(args):
    rows = []
    intervals = C.log_intervals()
    for key, info in C.all_runs().items():
        if info["name"] == "v5_ugt_probe":
            continue  # design split only (calibration run)
        h = C.heldout(key)
        allq = C.per_question(key)
        n_all = len(allq)
        sim_s, longest_db = sim_makespan(key)
        row = {"run": key, "version": info["version"], "spec": info["spec"], "evo": info["evo"],
               "memory": info["memory"], "n_heldout": len(h), "n_run": n_all,
               "accuracy": C.mean(m["correct"] for m in h.values())}
        for f in ("steps", "prompt_tok", "cached_tok", "uncached_tok", "output_tok", "llm_s", "db_s", "wall_s"):
            row[f] = C.mean(m[f] for m in h.values())
        row["cache_hit_share"] = sum(m["cached_tok"] for m in h.values()) / max(1, sum(m["prompt_tok"] for m in h.values()))
        row["makespan_sim_h"] = sim_s / 3600
        row["longest_db_h"] = longest_db / 3600
        row["usd_per_1k_sim"] = sim_s / 3600 / n_all * 1000 * args.gpu_usd_per_hour
        llm_only_s, _ = sim_makespan(key, field="llm_s")
        row["makespan_llm_h"] = llm_only_s / 3600
        row["usd_per_1k_llm"] = llm_only_s / 3600 / n_all * 1000 * args.gpu_usd_per_hour
        iv = intervals.get(info["name"]) if info["version"] in ("v4", "v5") else None
        if iv:
            log_s = (iv[1] - iv[0]).total_seconds()
            row["makespan_log_h"] = log_s / 3600
            row["usd_per_1k_log"] = log_s / 3600 / n_all * 1000 * args.gpu_usd_per_hour
        # token-priced API view on heldout means
        cached, unc, out = row["cached_tok"], row["uncached_tok"], row["output_tok"]
        row["usd_per_1k_api"] = 1000 * (unc * args.api_in + cached * args.api_in * args.api_cached_factor
                                        + out * args.api_out) / 1e6
        row.update(latency_fit(key))
        rows.append(row)
    return rows


def breakeven(pairs):
    curves, summary = [], []
    for mem, ref, label, kind in pairs:
        if mem not in C.all_runs() or ref not in C.all_runs():
            continue
        pm, pr = C.per_question(mem), C.per_question(ref)
        by_db = defaultdict(list)
        for q, m in pm.items():
            if q in pr:
                by_db[m["db"]].append((m["pos"], m["llm_s"], pr[q]["llm_s"], m["prompt_tok"] - pr[q]["prompt_tok"]))
        cum_by_pos = defaultdict(list)  # pos -> per-db cumulative saving
        db_be = {}
        max_pos = max(len(v) for v in by_db.values())
        for db, rows in by_db.items():
            rows.sort()
            cum, path = 0.0, []
            for pos, ls_m, ls_r, _ in rows:
                cum += ls_r - ls_m
                path.append(cum)
                cum_by_pos[pos].append(cum)
            for pos in range(len(rows), max_pos):
                cum_by_pos[pos].append(cum)  # a finished database keeps its final total
            # per-db break-even: first position after which the cumulative saving stays > 0
            be = None
            for i in range(len(path)):
                if all(v > 0 for v in path[i:]):
                    be = i
                    break
            db_be[db] = be
        mean_cum = {p: C.mean(v) for p, v in sorted(cum_by_pos.items())}
        pooled_be = None
        ps = sorted(mean_cum)
        for i, p in enumerate(ps):
            if all(mean_cum[x] > 0 for x in ps[i:]):
                pooled_be = p
                break
        first = [r for rows in by_db.values() for r in rows if r[0] == 0]
        for p in ps:
            curves.append({"pair": label, "kind": kind, "position": p + 1, "n_dbs": len(cum_by_pos[p]),
                           "mean_cum_saving_s": mean_cum[p]})
        never = sum(1 for v in db_be.values() if v is None)
        finite = sorted(v for v in db_be.values() if v is not None)
        summary.append({
            "pair": label, "kind": kind, "memory_run": mem, "reference_run": ref,
            "breakeven_question_pooled": None if pooled_be is None else pooled_be + 1,
            "breakeven_question_median_db": (finite[len(finite) // 2] + 1) if finite else None,
            "dbs_never_breaking_even": never, "n_dbs": len(db_be),
            "max_deficit_s_per_db": max(0.0, -min(mean_cum.values())),
            "first_question_extra_s": C.mean(r[1] - r[2] for r in first),
            "first_question_extra_prompt_tok": C.mean(r[3] for r in first),
            "total_saving_s_per_db": C.mean(sum(x[2] - x[1] for x in rows) for rows in by_db.values()),
            "mean_saving_s_per_q": C.mean(r[2] - r[1] for rows in by_db.values() for r in rows),
        })
    return curves, summary


def plot_breakeven(curves, path):
    plt = C.plt_setup()
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.4), sharey=False)
    for ax, kind, title in ((axes[0], "clean", "Memory is the only difference"),
                            (axes[1], "config", "Whole configurations vs same-version baseline")):
        C.style(ax)
        labels = list(dict.fromkeys(c["pair"] for c in curves if c["kind"] == kind))
        for i, lab in enumerate(labels):
            pts = [c for c in curves if c["pair"] == lab]
            ax.plot([c["position"] for c in pts], [c["mean_cum_saving_s"] for c in pts],
                    color=C.SERIES[i % len(C.SERIES)], linewidth=2, label=lab)
        ax.axhline(0, color=C.INK2, linewidth=1)
        ax.set_xlabel("Question number within its database")
        ax.set_title(title, loc="left", color=C.INK, fontsize=10)
        ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=2)
    axes[0].set_ylabel("Cumulative LLM seconds saved\nper database (mean over DBs)")
    fig.suptitle("Memory break-even: cumulative LLM time saved vs. no-memory reference", x=0.01, ha="left",
                 color=C.INK)
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)


def add_args(p):
    p.add_argument("--gpu-usd-per-hour", type=float, default=C.GPU_USD_PER_HOUR)
    p.add_argument("--api-in", type=float, default=C.API_IN_USD_PER_M, help="$ per 1M uncached input tokens")
    p.add_argument("--api-out", type=float, default=C.API_OUT_USD_PER_M, help="$ per 1M output tokens")
    p.add_argument("--api-cached-factor", type=float, default=C.API_CACHED_FACTOR)


def main(argv=None):
    p = argparse.ArgumentParser()
    add_args(p)
    args = p.parse_args(argv)
    od = C.out_dir("cost")
    rows = run_table(args)
    cols = ["run", "version", "spec", "evo", "memory", "n_heldout", "n_run", "accuracy", "steps", "prompt_tok",
            "cached_tok", "uncached_tok", "output_tok", "cache_hit_share", "llm_s", "db_s", "wall_s",
            "makespan_sim_h", "longest_db_h", "makespan_log_h", "makespan_llm_h", "usd_per_1k_sim", "usd_per_1k_log",
            "usd_per_1k_llm",
            "usd_per_1k_api", "a_s", "b_ms_per_out_tok", "c_ms_per_uncached_tok", "r2", "n_calls"]
    C.write_csv(os.path.join(od, "per_run.csv"), rows, cols)
    C.write_csv(os.path.join(od, "latency_fit.csv"), rows,
                ["run", "spec", "a_s", "b_ms_per_out_tok", "c_ms_per_uncached_tok", "r2", "n_calls"])
    curves, summ = breakeven(PAIRS)
    C.write_csv(os.path.join(od, "breakeven.csv"), curves)
    C.write_csv(os.path.join(od, "breakeven_summary.csv"), summ)
    plot_breakeven(curves, os.path.join(od, "breakeven.png"))
    C.write_json(os.path.join(od, "summary.json"), {
        "params": {"gpu_usd_per_hour": args.gpu_usd_per_hour, "api_in_usd_per_m": args.api_in,
                   "api_out_usd_per_m": args.api_out, "api_cached_factor": args.api_cached_factor,
                   "concurrency": C.CONCURRENCY},
        "runs": rows, "breakeven": summ})
    print(f"cost: {len(rows)} runs, {len(summ)} break-even pairs -> {od}")


if __name__ == "__main__":
    main()
