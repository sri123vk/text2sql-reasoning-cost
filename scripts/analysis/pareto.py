#!/usr/bin/env python3
"""Pareto frontier: accuracy vs LLM s/question and vs $ per 1,000 questions,
for every v4/v5 run on the 300 held-out questions (evolving-database runs and the
design-only UGT calibration run excluded).

Whiskers: 95% percentile intervals of each run's mean from one paired bootstrap
(the same resampled question set is applied to every run, B=2000, seed 0).
$ per 1k uses the GPU-bound makespan (8-way database scheduling of LLM seconds,
see cost_model.py) times the GPU price; its whisker scales the LLM-s interval
proportionally (an approximation).
A run is on the frontier if no other run is at least as accurate and at most as costly
(strictly better in one).

Outputs (results/analysis/pareto/): pareto.csv, pareto_llm_s.png, pareto_usd.png
"""
import argparse
import os
import random

import common as C
import cost_model


def runs():
    return [k for k, i in C.all_runs().items()
            if i["version"] in ("v4", "v5") and not i["evo"] and i["name"] != "v5_ugt_probe"]


def frontier(points):
    """points: list of (cost, acc). Returns indexes of non-dominated points."""
    out = []
    for i, (c, a) in enumerate(points):
        dom = any((c2 <= c and a2 >= a) and (c2 < c or a2 > a) for j, (c2, a2) in enumerate(points) if j != i)
        if not dom:
            out.append(i)
    return out


def main(argv=None):
    p = argparse.ArgumentParser()
    cost_model.add_args(p)
    args = p.parse_args(argv)
    od = C.out_dir("pareto")
    keys = runs()
    qs = C.common_heldout(*keys)
    n = len(qs)
    data = {k: C.heldout(k) for k in keys}
    acc = {k: [data[k][q]["correct"] for q in qs] for k in keys}
    lls = {k: [data[k][q]["llm_s"] for q in qs] for k in keys}
    rng = random.Random(C.SEED)
    boots = {k: ([], []) for k in keys}
    for _ in range(C.N_BOOT):
        idx = [rng.randrange(n) for _ in range(n)]
        for k in keys:
            boots[k][0].append(sum(acc[k][i] for i in idx) / n)
            boots[k][1].append(sum(lls[k][i] for i in idx) / n)
    rows = []
    for k in keys:
        a, l = C.mean(acc[k]), C.mean(lls[k])
        alo, ahi = C.pct(boots[k][0])
        llo, lhi = C.pct(boots[k][1])
        mk, _ = cost_model.sim_makespan(k, field="llm_s")
        usd = mk / 3600 / len(C.per_question(k)) * 1000 * args.gpu_usd_per_hour
        mk_w, _ = cost_model.sim_makespan(k, field="wall_s")
        usd_w = mk_w / 3600 / len(C.per_question(k)) * 1000 * args.gpu_usd_per_hour
        rows.append({"run": k, "version": C.all_runs()[k]["version"], "spec": C.all_runs()[k]["spec"],
                     "accuracy": a, "acc_lo": alo, "acc_hi": ahi, "llm_s": l, "llm_s_lo": llo, "llm_s_hi": lhi,
                     "output_tok": C.mean(data[k][q]["output_tok"] for q in qs),
                     "usd_per_1k": usd, "usd_lo": usd * llo / l, "usd_hi": usd * lhi / l,
                     "usd_per_1k_wall": usd_w, "n": n})
    for field, flag in (("llm_s", "frontier_llm_s"), ("usd_per_1k", "frontier_usd")):
        idx = frontier([(r[field], r["accuracy"]) for r in rows])
        for i, r in enumerate(rows):
            r[flag] = i in idx
    rows.sort(key=lambda r: r["llm_s"])
    C.write_csv(os.path.join(od, "pareto.csv"), rows)
    plot(rows, "llm_s", "llm_s_lo", "llm_s_hi", "frontier_llm_s", "LLM seconds per question (8-way batch)",
         os.path.join(od, "pareto_llm_s.png"))
    plot(rows, "usd_per_1k", "usd_lo", "usd_hi", "frontier_usd",
         r"\$ per 1,000 questions (L4 at \$" + f"{args.gpu_usd_per_hour:.2f}/h, GPU-bound makespan)",
         os.path.join(od, "pareto_usd.png"))
    C.write_json(os.path.join(od, "summary.json"), {"n_questions": n, "rows": rows})
    print(f"pareto: {len(rows)} runs on {n} common heldout questions -> {od}")


LABEL = {"v5/v5_baseline", "v4/v4_baseline", "v5/v5_combo_ngram", "v4/v4_combo", "v4/v4_baseline_ngram",
         "v5/v5_typed_ugt_echo_ngram", "v4/v4_combo_trust", "v5/v5_ugt_echo"}


def plot(rows, x, lo, hi, flag, xlabel, path):
    plt = C.plt_setup()
    fig, ax = plt.subplots(figsize=(9, 5.6))
    C.style(ax)
    for r in rows:
        on = r[flag]
        color = C.SERIES[0] if r["version"] == "v5" else C.SERIES[1]
        marker = "o" if r["spec"] == "none" else "s"
        ax.errorbar(r[x], 100 * r["accuracy"], xerr=[[r[x] - r[lo]], [r[hi] - r[x]]],
                    yerr=[[100 * (r["accuracy"] - r["acc_lo"])], [100 * (r["acc_hi"] - r["accuracy"])]],
                    fmt=marker, color=color, ecolor=color, elinewidth=0.8, alpha=1.0 if on else 0.45,
                    markersize=8 if on else 6, markeredgecolor=C.SURF, markeredgewidth=1.2, capsize=0)
        if on or r["run"] in LABEL:
            ax.annotate(C.short(r["run"]), (r[x], 100 * r["accuracy"]), xytext=(5, 4),
                        textcoords="offset points", fontsize=7.5, color=C.INK if on else C.INK2)
    fr = sorted((r for r in rows if r[flag]), key=lambda r: r[x])
    ax.step([r[x] for r in fr], [100 * r["accuracy"] for r in fr], where="post", color=C.INK, linewidth=1.2,
            linestyle="--", label="Pareto frontier")
    from matplotlib.lines import Line2D
    handles = [Line2D([], [], color=C.SERIES[0], marker="o", linestyle="", label="v5"),
               Line2D([], [], color=C.SERIES[1], marker="o", linestyle="", label="v4"),
               Line2D([], [], color=C.INK2, marker="o", linestyle="", label="no speculation"),
               Line2D([], [], color=C.INK2, marker="s", linestyle="", label="n-gram speculation"),
               Line2D([], [], color=C.INK, linestyle="--", label="Pareto frontier")]
    ax.legend(handles=handles, frameon=False, fontsize=8, loc="lower right")
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Execution accuracy, held-out 300 (%)")
    ax.set_title("Accuracy vs. reasoning cost (whiskers: paired bootstrap 95% CI)", loc="left", color=C.INK)
    xmax = sorted(r[x] for r in rows)[-1]
    if xmax > 4 * sorted(r[x] for r in rows)[-2]:
        ax.set_xlim(right=sorted(r[x] for r in rows)[-2] * 1.15)
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    main()
