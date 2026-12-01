#!/usr/bin/env python3
"""Two-sided cost model: LLM cost (from scripts/analysis/cost_model.py) + warehouse execution
cost of every query the agent made, priced like BigQuery on-demand and, as an alternative,
Snowflake-style compute time. Single entry point:

  python scripts/analysis/warehouse/run.py [--db-dir ../bird_duckdb/duckdb] [--scales 1,10,...]
         [--metadata-mode api|sql] [--result-cache question|database|none]
         [--bq-usd-per-tib 6.25] [--bq-min-mib 10]
         [--sf-size XS] [--sf-usd-per-credit 3.0] [--sf-mibps 500] [--sf-overhead-s 0.2]
         [--sf-sharing 8]
         [--gpu-usd-per-hour 0.71] [--api-in 1.0] [--api-out 4.0] [--api-cached-factor 0.1]

Outputs (results/analysis/warehouse/):
  cache/catalog_<db>.json   per-column BigQuery logical bytes (built once from the DuckDB files)
  cache/refs.json.gz        parsed table/column references per (db, SQL)
  queries.csv.gz            one row per warehouse query (scale-free attributes)
  per_question.csv          heldout questions: LLM $ (GPU, API) and warehouse $ at 1x / headline
  per_run.csv               per run, $ per 1,000 heldout questions, shares, query mix
  mechanisms.csv            each run vs its reference: warehouse delta with cluster-bootstrap CI
  joint.csv                 per run x config (GPU+BQ, API+BQ) x scale: total $/1k, $/correct
  winners.csv, crossover.csv, sensitivity.csv, summary.json
  scale_sweep.png, decomposition.png, REPORT.md
"""
import argparse
import csv
import gzip
import math
import os
import sys
from collections import defaultdict

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy lstsq in cost_model; avoids OpenBLAS buffer failures
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import common as C  # noqa: E402
import cost_model  # noqa: E402
import catalog as K  # noqa: E402
import model as M  # noqa: E402

OUT = C.out_dir("warehouse")
CACHE = os.path.join(OUT, "cache")
CATS = ["metadata", "probe", "draft", "submit", "branch", "memory_verify", "maintenance"]
PLOT_RUNS = ["v4/v4_baseline", "v4/v4_branch_on_error", "v5/v5_baseline", "v5/v5_combo_ngram",
             "v5/v5_mem_ngram", "v5/v5_nothink_mem_ngram"]


def parse_args(argv=None):
    p = argparse.ArgumentParser()
    cost_model.add_args(p)
    p.add_argument("--db-dir", default=os.path.join(os.path.dirname(C.ROOT), "bird_duckdb", "duckdb"))
    p.add_argument("--scales", default="1,10,100,1000,10000,100000")
    p.add_argument("--headline-scale", type=float, default=1000.0)
    p.add_argument("--metadata-mode", choices=["api", "sql"], default="api")
    p.add_argument("--result-cache", choices=["question", "database", "none"], default="question")
    p.add_argument("--bq-usd-per-tib", type=float, default=6.25)
    p.add_argument("--bq-min-mib", type=float, default=10.0)
    p.add_argument("--sf-size", choices=list(M.SF_SIZES), default="XS")
    p.add_argument("--sf-usd-per-credit", type=float, default=3.0)
    p.add_argument("--sf-mibps", type=float, default=500.0,
                   help="logical MiB/s scanned per credit-hour of warehouse (XS)")
    p.add_argument("--sf-overhead-s", type=float, default=0.2)
    p.add_argument("--sf-sharing", type=float, default=float(C.CONCURRENCY),
                   help="concurrent agents sharing one warehouse (session view)")
    return p.parse_args(argv)


def price_params(a, **over):
    mult = M.SF_SIZES[a.sf_size]
    p = {"metadata_mode": a.metadata_mode, "result_cache": a.result_cache, "bq_usd_per_tib": a.bq_usd_per_tib,
         "bq_min_mib": a.bq_min_mib, "sf_overhead_s": a.sf_overhead_s, "sf_bps": a.sf_mibps * M.MIB * mult,
         "sf_credits_per_hour": mult, "sf_usd_per_credit": a.sf_usd_per_credit}
    p.update(over)
    return p


# ---------------------------------------------------------------------------- extraction


def load_catalogs(db_dir):
    cats = {}
    for f in sorted(os.listdir(db_dir)):
        if f.endswith(".duckdb"):
            db = f[: -len(".duckdb")]
            cat = K.Catalog(K.load(db, db_dir, CACHE))
            cats[db] = cat
            cats[db + "#schema"] = cat.sqlglot_schema()
    return cats


def extract_all(cats):
    rc = M.RefCache(os.path.join(CACHE, "refs.json.gz"))
    queries = {}
    for key, info in C.all_runs().items():
        if info["name"] == "v5_ugt_probe":
            continue  # design split only (calibration run), as in cost_model.py
        queries[key] = M.extract_run(key, info, C.load(key), cats, rc, info["dir"])
        C.per_question(key)    # keep the small per-question metrics cached ...
        C.load.cache_clear()   # ... but not the raw traces (memory)
        rc.save()
    return queries


def llm_side(a):
    """$ per 1k questions on the LLM side, computed exactly as cost_model.run_table does
    (GPU view = usd_per_1k_sim, API view = usd_per_1k_api) without its latency fits, which
    would re-load every raw trace."""
    out = {}
    for key, info in C.all_runs().items():
        if info["name"] == "v5_ugt_probe":
            continue
        h = C.heldout(key)
        n_all = len(C.per_question(key))
        sim_s, _ = cost_model.sim_makespan(key)
        cached = C.mean(m["cached_tok"] for m in h.values())
        unc = C.mean(m["uncached_tok"] for m in h.values())
        outt = C.mean(m["output_tok"] for m in h.values())
        out[key] = {"gpu": sim_s / 3600 / n_all * 1000 * a.gpu_usd_per_hour,
                    "api": 1000 * (unc * a.api_in + cached * a.api_in * a.api_cached_factor + outt * a.api_out) / 1e6,
                    "acc": C.mean(m["correct"] for m in h.values()), "n_run": n_all, "n_heldout": len(h)}
    return out


# ---------------------------------------------------------------------------- pricing


def question_costs(qs, scale, p):
    """qid -> {'bq': $, 'sf_s': s, 'cat_bq': {cat: $}, 'n_billed': int}, plus maintenance totals."""
    per_q = defaultdict(lambda: {"bq": 0.0, "sf_s": 0.0, "n_billed": 0, "cat_bq": defaultdict(float),
                                 "bytes": 0.0})
    maint = {"bq": 0.0, "sf_s": 0.0, "n": 0}
    for q in qs:
        bq, sf = M.query_cost(q, scale, p)
        if q["category"] == "maintenance":
            maint["bq"] += bq
            maint["sf_s"] += sf
            maint["n"] += 1
            continue
        d = per_q[q["qid"]]
        d["bq"] += bq
        d["sf_s"] += sf
        d["cat_bq"][q["category"]] += bq
        if bq > 0:
            d["n_billed"] += q["n_exec"]
            d["bytes"] += q["n_exec"] * q["bytes"] * scale
    return per_q, maint


def run_warehouse(key, qs, scale, p, n_run):
    """Per-1k-heldout-question warehouse figures for one run at one scale."""
    pq_all = C.per_question(key)
    held = {q for q, m in pq_all.items() if m["split"] == "heldout"}
    per_q, maint = question_costs(qs, scale, p)
    z = {"bq": 0.0, "sf_s": 0.0, "n_billed": 0, "cat_bq": {}, "bytes": 0.0}
    rows = [per_q.get(q, z) for q in held]
    n = len(held)
    m_bq = maint["bq"] / n_run * 1000  # maintenance spread over every question of the run
    m_sf = maint["sf_s"] / n_run * 1000
    out = {"bq_usd_1k": 1000 * sum(r["bq"] for r in rows) / n + m_bq,
           "sf_busy_s_1k": 1000 * sum(r["sf_s"] for r in rows) / n + m_sf,
           "billed_q_per_q": sum(r["n_billed"] for r in rows) / n,
           "gib_per_q": sum(r["bytes"] for r in rows) / n / 2 ** 30,
           "llm_s_per_q": C.mean(pq_all[q]["llm_s"] for q in held)}
    for c in CATS:
        out["bq_" + c] = 1000 * sum(r["cat_bq"].get(c, 0.0) for r in rows) / n
    out["bq_maintenance"] = m_bq
    out["sf_busy_usd_1k"] = M.sf_usd(out["sf_busy_s_1k"], p)
    out["sf_session_usd_1k"] = M.sf_usd((1000 * out["llm_s_per_q"] + out["sf_busy_s_1k"])
                                        / p.get("sf_sharing", C.CONCURRENCY), p)
    return out, per_q


class FastBQ:
    """Vectorized BigQuery $ per 1k heldout questions as a function of scale (for sweeps)."""

    def __init__(self, key, qs, p, n_heldout, n_run):
        import numpy as np
        held = {q for q, m in C.per_question(key).items() if m["split"] == "heldout"}
        b, nt, ne, w = [], [], [], []
        fixed = 0.0  # scale-free $ (metadata in sql mode is approximated as scale-dependent below)
        for q in qs:
            if q["category"] != "maintenance" and q["qid"] not in held:
                continue
            if M.query_cost(q, 1.0, p) == (0.0, 0.0) and M.query_cost(q, 1e6, p) == (0.0, 0.0):
                continue
            weight = (1000 / n_heldout) if q["category"] != "maintenance" else (1000 / n_run)
            if q["category"] == "metadata":
                # sql mode: info-schema minimum + preview of the table
                fixed += weight * (p["bq_min_mib"] * M.MIB if q["action"] != "memory_preview" else 0) \
                    / M.TIB * p["bq_usd_per_tib"]
                if q["action"] in ("describe_table", "memory_preview"):
                    b.append(q["bytes"]); nt.append(1); ne.append(1); w.append(weight)
                continue
            b.append(q["bytes"]); nt.append(q["n_tables"]); ne.append(q["n_exec"]); w.append(weight)
        self.np = np
        self.b, self.nt, self.ne, self.w = (np.asarray(x, float) for x in (b, nt, ne, w))
        self.fixed = fixed
        self.minb = p["bq_min_mib"] * M.MIB
        self.price = p["bq_usd_per_tib"] / M.TIB

    def __call__(self, scale):
        np = self.np
        billed = np.maximum(self.b * scale, self.minb * self.nt)
        return self.fixed + float((self.w * self.ne * billed).sum()) * self.price


def crossover(f, target, lo=1e-3, hi=1e9):
    """Smallest scale S with f(S) >= target (f increasing); None if never within [lo, hi]."""
    if f(lo) >= target:
        return lo
    if f(hi) < target:
        return None
    a, b = math.log10(lo), math.log10(hi)
    for _ in range(60):
        m = (a + b) / 2
        if f(10 ** m) >= target:
            b = m
        else:
            a = m
    return 10 ** b


# ---------------------------------------------------------------------------- comparisons


def references():
    refs = {}
    for key, info in C.all_runs().items():
        if info["evo"]:
            refs[key] = C.EVO_BASE
        else:
            refs[key] = C.BASELINE[info["version"]]
    return refs


def mechanism_table(per_q_h, llm_q, runs_meta, scale_label):
    rows = []
    for key, ref in references().items():
        if key == ref or key not in per_q_h or ref not in per_q_h:
            continue
        qs = C.common_heldout(key, ref)
        a, b = per_q_h[key], per_q_h[ref]
        z = {"bq": 0.0, "n_billed": 0, "cat_bq": {}, "bytes": 0.0}
        da = [1000 * (a.get(q, z)["bq"] - b.get(q, z)["bq"]) for q in qs]
        clusters = [C.per_question(key)[q]["db"] for q in qs]
        lo, hi = C.cluster_boot(da, clusters)
        dn = C.mean(a.get(q, z)["n_billed"] - b.get(q, z)["n_billed"] for q in qs)
        dllm = C.mean(1000 * (llm_q[key][q]["api"] - llm_q[ref][q]["api"]) for q in qs)
        row = {"run": key, "reference": ref, "mechanisms": runs_meta[key]["mechanisms"], "n": len(qs),
               f"d_bq_usd_1k_{scale_label}": C.mean(da), "ci_lo": lo, "ci_hi": hi,
               "d_billed_q_per_q": dn, "d_api_usd_1k": dllm}
        for c in CATS[:-1]:
            row["d_" + c] = C.mean(1000 * (a.get(q, z)["cat_bq"].get(c, 0.0) - b.get(q, z)["cat_bq"].get(c, 0.0))
                                   for q in qs)
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------- plots


def plot_sweep(sweep, llm, path, scales):
    plt = C.plt_setup()
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), sharey=True)
    for ax, cfg, title in ((axes[0], "gpu", "(a) self-hosted GPU + BigQuery"),
                           (axes[1], "api", "(b) API LLM + BigQuery")):
        C.style(ax)
        for i, key in enumerate(PLOT_RUNS):
            if key not in sweep:
                continue
            xs = sorted(sweep[key])
            ys = [llm[key][cfg] + sweep[key][s] for s in xs]
            ax.plot(xs, ys, color=C.SERIES[i], linewidth=2, label=C.short(key))
            ax.plot(xs, [llm[key][cfg]] * len(xs), color=C.SERIES[i], linewidth=1, linestyle=":")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xlabel("Data scale-up factor vs. BIRD (log)")
        ax.set_title(title, loc="left", color=C.INK, fontsize=10)
    axes[0].set_ylabel("Total $ per 1,000 questions (log)\nsolid: LLM + warehouse, dotted: LLM only")
    axes[0].legend(frameon=False, fontsize=8, loc="upper left")
    fig.suptitle("Two-sided cost vs. data size: where warehouse cost overtakes LLM cost", x=0.01, ha="left",
                 color=C.INK)
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)


def plot_decomp(per_run, path, label):
    plt = C.plt_setup()
    keys = [k for k in DECOMP_RUNS if k in per_run]
    cats = [c for c in CATS if any(per_run[k]["bq_" + c] > 0 for k in keys)]
    fig, ax = plt.subplots(figsize=(10, 0.42 * len(keys) + 1.6))
    C.style(ax, grid="x")
    left = [0.0] * len(keys)
    for i, c in enumerate(cats):
        vals = [per_run[k]["bq_" + c] for k in keys]
        ax.barh(range(len(keys)), vals, left=left, color=C.SERIES[i % len(C.SERIES)], label=c,
                edgecolor=C.SURF, linewidth=1.5, height=0.7)
        left = [l + v for l, v in zip(left, vals)]
    ax.set_yticks(range(len(keys)))
    ax.set_yticklabels([C.short(k) for k in keys], fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel(f"BigQuery $ per 1,000 heldout questions at {label} data")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    ax.set_title(f"Warehouse cost by query category ({label} data, on-demand $6.25/TiB)", loc="left",
                 color=C.INK, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)


DECOMP_RUNS = ["v3/baseline", "v3/db_memory", "v3/db_memory_prefix", "v3/schema_upfront", "v3/combo",
               "v4/v4_baseline", "v4/v4_branch_on_error", "v4/v4_baseline_submit_draft", "v4/v4_plan_cache",
               "v4/v4_no_thoughts", "v4/v4_combo", "v4/v4_combo_branch", "v4/evo_nomem", "v4/evo_refresh",
               "v4/evo_flush", "v5/v5_baseline", "v5/v5_schema_combo_ngram", "v5/v5_combo_ngram",
               "v5/v5_mem_ngram", "v5/v5_nothink_mem_ngram", "v5/v5_ugt_echo_ngram"]


# ---------------------------------------------------------------------------- main


def fmt(v, d=2):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "-"
    if isinstance(v, float):
        if abs(v) >= 100:
            return f"{v:,.0f}"
        if abs(v) >= 0.01 or v == 0:
            return f"{v:.{d}f}"
        return f"{v:.2g}"
    return str(v)


def main(argv=None):
    a = parse_args(argv)
    scales = [float(s) for s in a.scales.split(",")]
    hs = a.headline_scale
    if hs not in scales:
        scales.append(hs)
    if 1.0 not in scales:
        scales.append(1.0)
    scales.sort()
    p = price_params(a)
    p["sf_sharing"] = a.sf_sharing
    lab = lambda s: f"{s:g}x"  # noqa: E731

    cats = load_catalogs(a.db_dir)
    queries = extract_all(cats)
    runs_meta = C.all_runs()

    # LLM side, from the analysis layer (same parameters)
    llm = llm_side(a)

    # per-question LLM $ (API exact; GPU: run's $/1k allocated in proportion to LLM seconds)
    llm_q = {}
    for key in queries:
        pq = C.per_question(key)
        mean_llm = C.mean(m["llm_s"] for m in pq.values())
        llm_q[key] = {q: {"api": (m["uncached_tok"] * a.api_in + m["cached_tok"] * a.api_in * a.api_cached_factor
                                  + m["output_tok"] * a.api_out) / 1e6,
                          "gpu": llm[key]["gpu"] / 1000 * m["llm_s"] / mean_llm}
                      for q, m in pq.items()}

    # ---- queries.csv.gz
    qcols = ["run", "qid", "db", "split", "step", "action", "category", "n_exec", "billable", "dup_q", "dup_db",
             "n_tables", "n_cols", "bytes", "method"]
    with gzip.open(os.path.join(OUT, "queries.csv.gz"), "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=qcols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for qs in queries.values():
            w.writerows(qs)

    # ---- per run at 1x and headline scale; per question at headline
    per_run, per_q_head, per_q_1x = {}, {}, {}
    for key, qs in queries.items():
        r = {"run": key, "version": runs_meta[key]["version"], "mechanisms": runs_meta[key]["mechanisms"],
             "accuracy": llm[key]["acc"], "llm_gpu_usd_1k": llm[key]["gpu"], "llm_api_usd_1k": llm[key]["api"]}
        for s, store in ((1.0, per_q_1x), (hs, per_q_head)):
            w_, pq = run_warehouse(key, qs, s, p, llm[key]["n_run"])
            store[key] = pq
            for k2, v in w_.items():
                r[f"{k2}@{lab(s)}"] = v
        nq = [q for q in qs if q["split"] == "heldout"]
        r["sql_queries_per_q"] = sum(q["n_exec"] for q in nq if q["category"] not in ("metadata",)) / llm[key]["n_heldout"]
        r["metadata_calls_per_q"] = sum(1 for q in nq if q["action"] in ("list_tables", "describe_table")) / llm[key]["n_heldout"]
        r["parse_qualify_share"] = C.mean(1.0 if q["method"] == "qualify" else 0.0
                                          for q in nq if q["method"] != "meta") if nq else float("nan")
        r["min_bound_share@1x"] = C.mean(
            1.0 if q["bytes"] < p["bq_min_mib"] * M.MIB * q["n_tables"] else 0.0
            for q in nq if q["method"] != "meta" and q["n_tables"]) if nq else float("nan")
        for s in (1.0, hs):
            L = lab(s)
            bq = r[f"bq_usd_1k@{L}"]
            r[f"total_gpu_bq@{L}"] = llm[key]["gpu"] + bq
            r[f"total_api_bq@{L}"] = llm[key]["api"] + bq
            r[f"wh_share_gpu@{L}"] = bq / r[f"total_gpu_bq@{L}"]
            r[f"wh_share_api@{L}"] = bq / r[f"total_api_bq@{L}"]
            r[f"total_gpu_sf_session@{L}"] = llm[key]["gpu"] + r[f"sf_session_usd_1k@{L}"]
        per_run[key] = r
    C.write_csv(os.path.join(OUT, "per_run.csv"), list(per_run.values()))

    # per-question file (heldout)
    pq_rows = []
    for key, qs in queries.items():
        pqm = C.per_question(key)
        for q, m in pqm.items():
            if m["split"] != "heldout":
                continue
            d1 = per_q_1x[key].get(q, {"bq": 0.0, "n_billed": 0, "sf_s": 0.0})
            dh = per_q_head[key].get(q, {"bq": 0.0, "n_billed": 0, "sf_s": 0.0})
            pq_rows.append({"run": key, "qid": q, "db": m["db"], "correct": m["correct"], "steps": m["steps"],
                            "llm_gpu_usd": llm_q[key][q]["gpu"], "llm_api_usd": llm_q[key][q]["api"],
                            "bq_usd@1x": d1["bq"], f"bq_usd@{lab(hs)}": dh["bq"],
                            "billed_queries": dh["n_billed"], f"sf_busy_s@{lab(hs)}": dh["sf_s"]})
    C.write_csv(os.path.join(OUT, "per_question.csv"), pq_rows)

    # ---- sweeps, joint view, winners, crossover
    fast = {k: FastBQ(k, qs, p, llm[k]["n_heldout"], llm[k]["n_run"]) for k, qs in queries.items()}
    sweep = {k: {s: f(s) for s in scales} for k, f in fast.items()}
    joint, winners, cross = [], [], []
    for k in queries:
        for s in scales:
            for cfg in ("gpu", "api"):
                tot = llm[k][cfg] + sweep[k][s]
                joint.append({"run": k, "config": "GPU+BQ" if cfg == "gpu" else "API+BQ", "scale": s,
                              "accuracy": llm[k]["acc"], "llm_usd_1k": llm[k][cfg], "bq_usd_1k": sweep[k][s],
                              "total_usd_1k": tot, "wh_share": sweep[k][s] / tot,
                              "usd_per_1k_correct": tot / llm[k]["acc"] if llm[k]["acc"] else float("nan")})
        cross.append({"run": k, "accuracy": llm[k]["acc"], "llm_gpu_usd_1k": llm[k]["gpu"],
                      "llm_api_usd_1k": llm[k]["api"],
                      "crossover_scale_gpu": crossover(fast[k], llm[k]["gpu"]),
                      "crossover_scale_api": crossover(fast[k], llm[k]["api"]),
                      "bq_usd_1k_at_1x": sweep[k][1.0], "bq_slope_usd_1k_per_scale": (fast[k](1e7) - fast[k](1e6)) / 9e6})
    C.write_csv(os.path.join(OUT, "joint.csv"), joint)
    C.write_csv(os.path.join(OUT, "crossover.csv"), cross)
    best_acc = max(llm[k]["acc"] for k in queries)
    for s in scales:
        for cfg in ("GPU+BQ", "API+BQ"):
            rows = [j for j in joint if j["scale"] == s and j["config"] == cfg]
            cheapest = min(rows, key=lambda j: j["total_usd_1k"])
            per_corr = min(rows, key=lambda j: j["usd_per_1k_correct"])
            good = [j for j in rows if j["accuracy"] >= best_acc - 0.05]
            cheapest_good = min(good, key=lambda j: j["total_usd_1k"])
            winners.append({"scale": s, "config": cfg,
                            "cheapest_run": cheapest["run"], "cheapest_total": cheapest["total_usd_1k"],
                            "cheapest_acc": cheapest["accuracy"],
                            "best_per_correct_run": per_corr["run"], "best_usd_per_1k_correct": per_corr["usd_per_1k_correct"],
                            "best_per_correct_acc": per_corr["accuracy"],
                            "cheapest_within5pt_run": cheapest_good["run"],
                            "cheapest_within5pt_total": cheapest_good["total_usd_1k"],
                            "cheapest_within5pt_acc": cheapest_good["accuracy"]})
    C.write_csv(os.path.join(OUT, "winners.csv"), winners)

    # ---- mechanisms at headline scale
    mech = mechanism_table(per_q_head, llm_q, runs_meta, lab(hs))
    C.write_csv(os.path.join(OUT, "mechanisms.csv"), mech)

    # ---- sensitivity (headline scale) for the version baselines / combos
    sens_runs = [k for k in list(C.BASELINE.values()) + list(C.COMBO.values()) + ["v4/v4_branch_on_error",
                                                                                  "v5/v5_mem_ngram"] if k in queries]
    variants = [("default", {}), ("metadata=sql", {"metadata_mode": "sql"}), ("cache=none", {"result_cache": "none"}),
                ("cache=database", {"result_cache": "database"}), ("no 10MiB minimum", {"bq_min_mib": 0.0})]
    sens = []
    for k in sens_runs:
        row = {"run": k}
        for name, over in variants:
            pp = dict(p, **over)
            for s in (1.0, hs):
                row[f"{name}@{lab(s)}"] = run_warehouse(k, queries[k], s, pp, llm[k]["n_run"])[0]["bq_usd_1k"]
        sens.append(row)
    C.write_csv(os.path.join(OUT, "sensitivity.csv"), sens)

    # ---- plots
    dense = [10 ** (i / 8) for i in range(0, 41)]  # 1x .. 100000x for a smooth plot
    plot_sweep({k: {s: fast[k](s) for s in dense} for k in PLOT_RUNS if k in fast}, llm,
               os.path.join(OUT, "scale_sweep.png"), dense)
    plot_decomp({k: {"bq_" + c2: per_run[k][f"bq_{c2}@{lab(hs)}"] for c2 in CATS} for k in per_run},
                os.path.join(OUT, "decomposition.png"), lab(hs))

    params = {k: v for k, v in vars(a).items()}
    C.write_json(os.path.join(OUT, "summary.json"), {"params": params, "scales": scales,
                                                     "catalog_bytes": {db: cats[db].total_bytes() for db in cats
                                                                       if not db.endswith("#schema")},
                                                     "winners": winners, "crossover": cross})
    conc = concentration(queries, hs, p)
    C.write_json(os.path.join(OUT, "concentration.json"), conc)
    write_report(a, p, hs, lab, per_run, mech, winners, cross, sens, cats, scales, sweep, llm, queries, conc)
    print(f"warehouse: {len(queries)} runs, {sum(len(v) for v in queries.values())} queries -> {OUT}")


def concentration(queries, hs, p):
    """How concentrated warehouse $ is (heldout queries of all runs at the headline scale)."""
    costs = []
    for qs in queries.values():
        for q in qs:
            if q["split"] != "heldout":
                continue
            c = M.query_cost(q, hs, p)[0]
            if c > 0:
                costs.append(c)
    costs.sort(reverse=True)
    tot = sum(costs)
    top = lambda f: sum(costs[: max(1, int(len(costs) * f))]) / tot  # noqa: E731
    return {"n_billed": len(costs), "total_usd": tot, "top1pct_share": top(0.01), "top10pct_share": top(0.10)}


# ---------------------------------------------------------------------------- report


def write_report(a, p, hs, lab, per_run, mech, winners, cross, sens, cats, scales, sweep, llm, queries, conc):
    H = lab(hs)
    L = []
    w = L.append
    dbs = sorted(d for d in cats if not d.endswith("#schema"))
    tot_mib = sum(cats[d].total_bytes() for d in dbs) / M.MIB
    allq = [q for qs in queries.values() for q in qs if q["method"] not in ("meta",)]
    meth = defaultdict(int)
    for q in allq:
        meth[q["method"]] += 1
    w("# Two-sided cost model: LLM + warehouse execution\n")
    w("Generated by `scripts/analysis/warehouse/run.py` from the saved traces (results/v3|v4|v5/*/scored.jsonl.gz). "
      "Every figure is per 1,000 heldout questions (300 per run) unless stated. The LLM side is the analysis "
      "layer's cost model (`scripts/analysis/cost_model.py`): GPU view = `usd_per_1k_sim` "
      f"(${a.gpu_usd_per_hour}/GPU-hour, simulated makespan over {C.CONCURRENCY} workers), API view = "
      f"`usd_per_1k_api` (${a.api_in}/M uncached input, {a.api_cached_factor:g}x for cached input, ${a.api_out}/M output). "
      "The warehouse side prices every query the agent caused to run.\n")
    w("## Assumptions\n")
    w(f"- **Bytes per column** are BigQuery *logical* bytes, computed exactly from the BIRD DuckDB files "
      f"(`cache/catalog_<db>.json`): 8 B per non-NULL INT64/FLOAT64/DATE/TIMESTAMP value, 1 B BOOL, 16 B NUMERIC, "
      f"2 B + UTF-8 length per STRING, 0 B per NULL. The {len(dbs)} databases total {tot_mib:,.0f} MiB of logical data.")
    w("- **Columns read**: sqlglot parses each query (duckdb dialect) and qualifies it against the DuckDB catalog "
      "(stars expanded, aliases and CTEs resolved); every referenced column of a base table is scanned in full "
      "(columnar storage, no partition pruning or clustering). `COUNT(*)` reads no column. Parse coverage: "
      + ", ".join(f"{k} {v / len(allq):.1%}" for k, v in sorted(meth.items(), key=lambda x: -x[1]))
      + " of executed-query rows (heuristic = alias/name binding after a qualify failure; regex = sqlglot could not parse).")
    w(f"- **BigQuery on-demand**: ${p['bq_usd_per_tib']}/TiB, {p['bq_min_mib']:g} MiB minimum per table referenced. "
      "LIMIT does not reduce bytes billed.")
    w("- **Failures**: queries that fail at parse/bind/catalog time are not billed; runtime failures "
      "(conversion, out-of-range, invalid input, timeout) are billed as a full scan. Harness-served repeats "
      "(already-timed-out queries) are not executed.")
    w(f"- **Result cache** = `{p['result_cache']}`: an identical SQL text already executed earlier in the same question "
      "is free (BigQuery/Snowflake 24 h result cache). This makes most `submit` actions free, because the agent usually "
      "submits the query it just ran.")
    w(f"- **Metadata** = `{p['metadata_mode']}`: list_tables/describe_table are served by free metadata APIs "
      "(BigQuery tables.list / tables.get / tabledata.list preview; Snowflake SHOW/DESCRIBE). The `metadata=sql` "
      "sensitivity row prices them as INFORMATION_SCHEMA queries plus a `SELECT * ... LIMIT 3` preview billed as a full table scan.")
    w("- **Hidden harness queries** are included: branch_on_error executes every candidate turn's query (candidate "
      "texts are not logged, so each candidate that ran is priced like the chosen query); v5 memory verifies each "
      "new join condition (2 uniqueness + 1 containment query, the typical path) and previews 20 rows of each described "
      "table; evolving-database `refresh` re-runs the defining query of each refreshed `values`/`join` fact "
      "(from maintain_log.jsonl, spread over all questions of the run). Scoring queries (gold/pred comparison) are excluded.")
    w(f"- **Scale-up factor S** multiplies every column's bytes (row count grows, schema and queries unchanged); the "
      f"10 MiB minimum does not scale. Headline scales: 1x (BIRD as is) and {H}.")
    w(f"- **Snowflake-style alternative**: warehouse {a.sf_size} ({M.SF_SIZES[a.sf_size]} credit/h) at "
      f"${a.sf_usd_per_credit}/credit; query time = {a.sf_overhead_s} s overhead + bytes / ({a.sf_mibps:g} MiB/s x size). "
      "*Busy* = per-second billing of query time only (ideal shared/serverless warehouse). *Session* = the warehouse "
      f"stays up for the whole agent session (LLM time + query time; 60 s auto-suspend never triggers between steps "
      f"seconds apart), shared by {a.sf_sharing:g} concurrent agents.")
    w("- All parameters are command-line flags; the trace data are the cluster runs already in results/.\n")

    def runrow(k):
        r = per_run[k]
        return {"run": C.short(k), "acc": fmt(r["accuracy"] * 100, 1),
                "gpu": fmt(r["llm_gpu_usd_1k"]), "api": fmt(r["llm_api_usd_1k"]),
                "q": fmt(r["sql_queries_per_q"]), "md": fmt(r["metadata_calls_per_q"]),
                "bq1": fmt(r["bq_usd_1k@1x"], 3), "bqh": fmt(r[f"bq_usd_1k@{H}"]),
                "gib": fmt(r[f"gib_per_q@{H}"]),
                "sgh": f"{r[f'wh_share_gpu@{H}']:.0%}", "sah": f"{r[f'wh_share_api@{H}']:.0%}",
                "sg1": f"{r['wh_share_gpu@1x']:.1%}",
                "sfb": fmt(r[f"sf_busy_usd_1k@{H}"]), "sfs": fmt(r[f"sf_session_usd_1k@{H}"]),
                "sfb1": fmt(r["sf_busy_usd_1k@1x"]), "sfs1": fmt(r["sf_session_usd_1k@1x"])}

    order = list(per_run)
    w("## 1. Per run: LLM vs. warehouse cost ($ per 1,000 questions)\n")
    w(f"q/Q = SQL executions per question (incl. harness), md/Q = metadata calls per question; GiB/Q = bytes billed per "
      f"question at {H}; share = warehouse share of the total.\n")
    w(C.md_table([runrow(k) for k in order],
                 ["run", "acc", "gpu", "api", "q", "md", "bq1", "bqh", "gib", "sg1", "sgh", "sah"],
                 ["run", "acc %", "LLM GPU $", "LLM API $", "q/Q", "md/Q", "BQ $ 1x", f"BQ $ {H}", f"GiB/Q {H}",
                  "WH share GPU 1x", f"WH share GPU {H}", f"WH share API {H}"]))
    r1 = [per_run[k] for k in order]
    w(f"\nAt 1x the warehouse is a rounding error: BIRD columns are tiny, "
      f"{C.mean(r['min_bound_share@1x'] for r in r1):.0%} of billed queries are at the 10 MiB-per-table minimum, and BigQuery "
      f"costs {min(r['bq_usd_1k@1x'] for r in r1):.3f}-{max(r['bq_usd_1k@1x'] for r in r1):.3f} $/1k "
      f"({min(r['wh_share_gpu@1x'] for r in r1):.1%}-{max(r['wh_share_gpu@1x'] for r in r1):.1%} of the GPU-view total). "
      f"At {H} it is {min(r[f'bq_usd_1k@{H}'] for r in r1):.1f}-{max(r[f'bq_usd_1k@{H}'] for r in r1):.1f} $/1k, "
      f"{min(r[f'wh_share_gpu@{H}'] for r in r1):.0%}-{max(r[f'wh_share_gpu@{H}'] for r in r1):.0%} of the GPU-view total "
      f"and {min(r[f'wh_share_api@{H}'] for r in r1):.0%}-{max(r[f'wh_share_api@{H}'] for r in r1):.0%} of the API-view total.\n")
    w("Snowflake-style alternative ($/1k):\n")
    w(C.md_table([runrow(k) for k in order if k in PLOT_RUNS + list(C.BASELINE.values()) + list(C.COMBO.values())],
                 ["run", "sfb1", "sfb", "sfs1", "sfs"],
                 ["run", "busy 1x", f"busy {H}", "session 1x", f"session {H}"]))
    w("\nUnder session billing the warehouse is paid while the LLM thinks, so its cost tracks LLM latency, not bytes: "
      "every mechanism that shortens the agent's wall time lowers it, and at 1x it is the dominant warehouse term.\n")

    w(f"## 2. Mechanisms: what moves warehouse cost (BigQuery, {H})\n")
    w("Each run vs. its reference (same-version baseline; evolving-database runs vs. evo_nomem), common heldout "
      "questions; Δ BQ $/1k with a 95% database-cluster bootstrap CI; Δ q/Q = billed executions per question; "
      "category columns split Δ BQ $/1k by query category; Δ API $ = LLM-side change (API view) for comparison.\n")
    mrows = sorted(mech, key=lambda r: r[f"d_bq_usd_1k_{H}"])
    w(C.md_table([{"run": C.short(r["run"]), "ref": C.short(r["reference"]),
                   "d": fmt(r[f"d_bq_usd_1k_{H}"]), "ci": f"[{fmt(r['ci_lo'])}, {fmt(r['ci_hi'])}]",
                   "dq": fmt(r["d_billed_q_per_q"]), "pr": fmt(r["d_probe"]), "dr": fmt(r["d_draft"]),
                   "su": fmt(r["d_submit"]), "br": fmt(r["d_branch"]), "mv": fmt(r["d_memory_verify"]),
                   "api": fmt(r["d_api_usd_1k"])} for r in mrows],
                 ["run", "ref", "d", "ci", "dq", "pr", "dr", "su", "br", "mv", "api"],
                 ["run", "reference", "Δ BQ $/1k", "95% CI", "Δ q/Q", "Δ probe", "Δ draft", "Δ submit", "Δ branch",
                  "Δ mem-verify", "Δ API $/1k"]))
    up = [r for r in mrows if r["ci_lo"] > 0]
    dn = [r for r in mrows if r["ci_hi"] < 0]
    w("\nSignificant increases (CI above 0): " + (", ".join(f"{C.short(r['run'])} (+{r[f'd_bq_usd_1k_{H}']:.1f})" for r in up[::-1]) or "none")
      + ". Significant decreases (CI below 0): " + (", ".join(f"{C.short(r['run'])} ({r[f'd_bq_usd_1k_{H}']:.1f})" for r in dn) or "none") + ".\n")
    md = {r["run"]: r for r in mech}
    noise = [md[k] for k in ("v3/baseline_rep", "v5/v5_baseline_o1", "v5/v5_baseline_o2", "v4/v4_baseline_ngram")
             if k in md]
    nf = max(abs(r[f"d_bq_usd_1k_{H}"]) for r in noise) if noise else float("nan")
    w(f"**Noise floor.** Warehouse cost is heavy-tailed: the top 1% of billed queries carry "
      f"{conc['top1pct_share']:.0%} of BigQuery $ at {H} (top 10%: {conc['top10pct_share']:.0%}), so one wide "
      "scan of a large text column moves a run's total by several $/1k. Runs that should not differ in warehouse "
      "behaviour (replicates and reorderings: "
      + ", ".join(f"{C.short(r['run'])} {r[f'd_bq_usd_1k_{H}']:+.1f}" for r in noise)
      + "; v4_baseline_ngram is lossless n-gram speculation, i.e. a timing-only change) differ by up to "
      f"{nf:.1f} $/1k, and v4_baseline_ngram's CI even excludes zero. Treat |Δ| below ~{nf:.0f} $/1k, and any "
      "single 'significant' row near that size, as noise.\n")
    w("**Mechanisms that increase warehouse cost.** "
      "(1) *branch_on_error* executes every candidate turn's query after a tool error. Its `branch` column "
      "(about +9-10 $/1k in both branch runs) is a structural cost, not sampling noise (the reference has no such "
      "queries); the run totals (+8-9 $/1k) are smaller because fewer error-recovery drafts follow, and on their own "
      "sit at the noise floor. "
      "(2) A full-schema prefix in place of memory (v5_schema_combo_ngram vs. v5_combo_ngram, the clean pair of "
      f"cost_model.py) costs {per_run['v5/v5_schema_combo_ngram'][f'bq_usd_1k@{H}'] - per_run['v5/v5_combo_ngram'][f'bq_usd_1k@{H}']:+.1f} $/1k, "
      "almost all in probes: with every column in view the agent runs wider exploratory queries; v3 schema_upfront "
      "shows no such effect, so this is suggestive only. "
      "(3) v5 memory's join verification (`mem-verify`, about +2-3 $/1k) is a new, hidden warehouse cost of "
      "building memory. "
      "(4) *submit_draft* adds no warehouse work by construction: the drafted submit is the last executed query, "
      "so the submission is a result-cache hit; its Δ is within noise.\n")
    w("**Mechanisms that decrease it.** Memory cuts the *probe* column most (the clearest cases beyond the noise "
      "floor are the v5 ugt/echo memory family and db_memory_hints; db_memory, evo_invalidate, evo_stale and "
      "v5_nothink_mem_ngram are at its edge): remembered values and join paths replace "
      "exploratory `SELECT DISTINCT` / trial queries, which are the scans that touch wide columns. Removing "
      "metadata calls does nothing under free metadata APIs, but under `metadata=sql` (Section 4) the "
      "describe-heavy baselines cost 2-3x more than the memory runs, because each describe's `SELECT * LIMIT 3` "
      "preview scans the whole table. loop_stop / v4_all / v4_best save by ending runaway questions early. "
      "Flushing memory on every change (evo_flush) forces re-exploration and is the most expensive evolving-database "
      "policy.\n")
    w(f"![decomposition](decomposition.png)\n")

    w("## 3. Joint optimization: total $ per 1,000 questions\n")
    w("Total = LLM + BigQuery. (a) self-hosted GPU + BigQuery, (b) API LLM + BigQuery.\n")
    key_runs = [k for k in PLOT_RUNS + list(C.BASELINE.values()) + list(C.COMBO.values()) + ["v3/db_memory_prefix", "v4/evo_refresh", "v4/evo_nomem"]
                if k in per_run]
    key_runs = list(dict.fromkeys(key_runs))
    w(C.md_table([{"run": C.short(k), "acc": fmt(per_run[k]["accuracy"] * 100, 1),
                   "a1": fmt(per_run[k]["total_gpu_bq@1x"]), "ah": fmt(per_run[k][f"total_gpu_bq@{H}"]),
                   "b1": fmt(per_run[k]["total_api_bq@1x"]), "bh": fmt(per_run[k][f"total_api_bq@{H}"]),
                   "ac": fmt(per_run[k][f"total_gpu_bq@{H}"] / per_run[k]["accuracy"]),
                   "bc": fmt(per_run[k][f"total_api_bq@{H}"] / per_run[k]["accuracy"])} for k in key_runs],
                 ["run", "acc", "a1", "ah", "b1", "bh", "ac", "bc"],
                 ["run", "acc %", "(a) 1x", f"(a) {H}", "(b) 1x", f"(b) {H}", f"(a) {H} per 1k correct",
                  f"(b) {H} per 1k correct"]))
    w("\nCheapest configuration by data scale (all runs; 'within 5 pt' = cheapest run whose accuracy is within 5 points "
      "of the best run):\n")
    w(C.md_table([{"s": f"{x['scale']:g}x", "cfg": x["config"], "c": f"{C.short(x['cheapest_run'])} ({fmt(x['cheapest_total'])}, {x['cheapest_acc']:.0%})",
                   "pc": f"{C.short(x['best_per_correct_run'])} ({fmt(x['best_usd_per_1k_correct'])})",
                   "g": f"{C.short(x['cheapest_within5pt_run'])} ({fmt(x['cheapest_within5pt_total'])}, {x['cheapest_within5pt_acc']:.0%})"}
                  for x in winners],
                 ["s", "cfg", "c", "pc", "g"],
                 ["scale", "config", "cheapest total (total $, acc)", "lowest $ per 1k correct", "cheapest within 5 pt"]))
    wb = {(x["scale"], x["config"]): x for x in winners}
    g1, a1 = wb[(1.0, "GPU+BQ")], wb[(1.0, "API+BQ")]
    gh, ah = wb[(hs, "GPU+BQ")], wb[(hs, "API+BQ")]
    gap1 = C.mean(per_run[k]["total_api_bq@1x"] / per_run[k]["total_gpu_bq@1x"] for k in per_run)
    gaph = C.mean(per_run[k][f"total_api_bq@{H}"] / per_run[k][f"total_gpu_bq@{H}"] for k in per_run)
    w(f"\n**Regimes.** At 1x the total is the LLM bill: self-hosted GPU is {gap1:.1f}x cheaper than the API on "
      f"average, and the cheapest configurations are the LLM-cheapest ones ({C.short(g1['cheapest_run'])} on GPU, "
      f"{C.short(a1['cheapest_run'])} on the API). At {H} the warehouse is most of the bill, the API/GPU ratio "
      f"shrinks to {gaph:.2f}x, and the ranking is decided by bytes scanned: the cheapest runs are those that issue "
      f"the fewest wide scans ({C.short(gh['cheapest_run'])}, accuracy {gh['cheapest_acc']:.0%}); among accurate runs "
      f"(within 5 points of the best) {C.short(gh['cheapest_within5pt_run'])} is cheapest under both LLM options. "
      "Mechanisms chosen for LLM savings (thought shortening, speculative decoding, submit_draft) stop mattering "
      "at large scale unless they also reduce queries; memory is the mechanism that pays on both sides.\n")
    w("\nCrossover: the data scale at which BigQuery cost equals LLM cost (warehouse dominates above it).\n")
    w(C.md_table([{"run": C.short(x["run"]), "g": fmt(x["crossover_scale_gpu"], 0) + "x" if x["crossover_scale_gpu"] else "-",
                   "a": fmt(x["crossover_scale_api"], 0) + "x" if x["crossover_scale_api"] else "-",
                   "sl": fmt(x["bq_slope_usd_1k_per_scale"] * 1000, 3)} for x in cross if x["run"] in key_runs],
                 ["run", "g", "a", "sl"],
                 ["run", "crossover vs GPU LLM", "crossover vs API LLM", "BQ $/1k per +1000x (marginal)"]))
    gx = [x["crossover_scale_gpu"] for x in cross if x["crossover_scale_gpu"]]
    ax_ = [x["crossover_scale_api"] for x in cross if x["crossover_scale_api"]]
    if gx and ax_:
        gx.sort(); ax_.sort()
        w(f"\nAcross all runs the crossover lies at {gx[0]:,.0f}x-{gx[-1]:,.0f}x (median {gx[len(gx)//2]:,.0f}x) against the "
          f"GPU LLM view and {ax_[0]:,.0f}x-{ax_[-1]:,.0f}x (median {ax_[len(ax_)//2]:,.0f}x) against the API view. "
          f"In absolute data size, 1000x BIRD is {tot_mib * 1000 / 1024 / 1024:.1f} TiB of logical data over the {len(dbs)} databases "
          f"({tot_mib * 1000 / len(dbs) / 1024:,.0f} GiB per database on average).\n")
    w("![scale sweep](scale_sweep.png)\n")

    w(f"## 4. Sensitivity (BigQuery $/1k)\n")
    cols = ["run"] + [c for c in sens[0] if c != "run"] if sens else []
    w(C.md_table([{c: (C.short(r[c]) if c == "run" else fmt(r[c], 3)) for c in cols} for r in sens], cols))
    w("\n## Files\n")
    w("- `per_run.csv`, `per_question.csv`, `queries.csv.gz` (one row per warehouse query, scale-free), `mechanisms.csv`, "
      "`joint.csv` (every run x config x scale), `winners.csv`, `crossover.csv`, `sensitivity.csv`, `summary.json`, "
      "`cache/` (catalog byte sizes, parsed references).")
    with open(os.path.join(OUT, "REPORT.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
