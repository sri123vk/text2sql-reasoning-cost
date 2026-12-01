#!/usr/bin/env python3
"""Reasoning elasticity of accuracy between matched conditions (held-out 300).

For each pair (treatment, reference) that differs mainly in how much the agent reasons:
  d_acc        accuracy difference (points)
  d_out        output tokens per question (all generated tokens)
  d_thought    Thought tokens per question (Qwen2.5-Coder tokenizer on the parsed Thought)
  d_steps      steps per question
  elasticity   d_acc per 100 output tokens, per 100 Thought tokens, and per step
95% CIs from a paired question bootstrap (B=2000, seed 0) of the ratio of mean differences.
A ratio CI is reported as 'unbounded' when the denominator's CI contains 0.

Output (results/analysis/elasticity/): elasticity.csv, elasticity.md
"""
import argparse
import os
import random

import common as C

# (treatment, reference, what differs)
PAIRS = [
    ("v3/short_thoughts", "v3/baseline", "one-sentence thoughts vs free thoughts"),
    ("v4/v4_no_thoughts", "v4/v4_baseline", "no thoughts vs free thoughts"),
    ("v4/v4_adaptive_thoughts", "v4/v4_baseline", "adaptive thoughts vs free thoughts"),
    ("v4/v4_no_thoughts_ngram", "v4/v4_baseline_ngram", "no thoughts vs free thoughts (n-gram)"),
    ("v4/v4_combo", "v4/v4_baseline", "combo vs baseline (whole config)"),
    ("v4/v4_combo_ngram", "v4/v4_baseline_ngram", "combo vs baseline (n-gram, whole config)"),
    ("v4/v4_combo_adaptive", "v4/v4_combo", "adaptive vs short thoughts inside combo"),
    ("v5/v5_nothink_mem_ngram", "v5/v5_mem_ngram", "no thoughts vs short thoughts (+gate) with v5 memory"),
    ("v5/v5_ugt_ngram", "v5/v5_nothink_mem_ngram", "uncertainty-gated thoughts vs no thoughts"),
    ("v5/v5_ugt_ngram", "v5/v5_mem_ngram", "uncertainty-gated vs always short thoughts (+gate)"),
    ("v5/v5_typed_ugt_echo_ngram", "v5/v5_ugt_echo_ngram", "typed thoughts vs short thoughts (UGT, echo)"),
    ("v5/v5_combo_ngram", "v5/v5_baseline", "combo_ngram vs baseline (whole config)"),
]


def ratio_ci(num, den, scale, seed=C.SEED, n=C.N_BOOT):
    m = len(num)
    rng = random.Random(seed)
    rs, ds = [], []
    for _ in range(n):
        idx = [rng.randrange(m) for _ in range(m)]
        sn = sum(num[i] for i in idx)
        sd = sum(den[i] for i in idx)
        ds.append(sd / m)
        if sd != 0:
            rs.append(scale * sn / sd)
    dlo, dhi = C.pct(ds)
    if dlo <= 0 <= dhi or len(rs) < 0.99 * n:
        return None, None
    return C.pct(rs)


def main(argv=None):
    argparse.ArgumentParser().parse_args(argv)
    od = C.out_dir("elasticity")
    rows = []
    for a, b, what in PAIRS:
        if a not in C.all_runs() or b not in C.all_runs():
            continue
        qs = C.common_heldout(a, b)
        ha, hb = C.heldout(a), C.heldout(b)
        ta, tb = C.thought_tokens(a), C.thought_tokens(b)
        dacc = [100 * (ha[q]["correct"] - hb[q]["correct"]) for q in qs]
        dout = [ha[q]["output_tok"] - hb[q]["output_tok"] for q in qs]
        dth = [ta.get(q, 0) - tb.get(q, 0) for q in qs]
        dst = [ha[q]["steps"] - hb[q]["steps"] for q in qs]
        alo, ahi = C.paired_boot(dacc)
        olo, ohi = C.paired_boot(dout)
        row = {"treatment": a, "reference": b, "differs_in": what, "n": len(qs),
               "acc_treat": C.mean(ha[q]["correct"] for q in qs), "acc_ref": C.mean(hb[q]["correct"] for q in qs),
               "d_acc_pts": C.mean(dacc), "d_acc_lo": alo, "d_acc_hi": ahi,
               "out_tok_treat": C.mean(ha[q]["output_tok"] for q in qs),
               "out_tok_ref": C.mean(hb[q]["output_tok"] for q in qs), "d_out_tok": C.mean(dout),
               "d_out_lo": olo, "d_out_hi": ohi,
               "thought_tok_treat": C.mean(ta.get(q, 0) for q in qs),
               "thought_tok_ref": C.mean(tb.get(q, 0) for q in qs), "d_thought_tok": C.mean(dth),
               "d_steps": C.mean(dst)}
        for name, den, scale in (("per100_out", dout, 100), ("per100_thought", dth, 100), ("per_step", dst, 1)):
            s = sum(den)
            row[f"elast_{name}"] = scale * sum(dacc) / s if s else float("nan")
            lo, hi = ratio_ci(dacc, den, scale)
            row[f"elast_{name}_lo"], row[f"elast_{name}_hi"] = lo, hi
        rows.append(row)
    C.write_csv(os.path.join(od, "elasticity.csv"), rows)

    def ci(r, k):
        lo, hi = r[f"{k}_lo"], r[f"{k}_hi"]
        return f"{r[k]:+.2f} [{lo:+.2f}, {hi:+.2f}]" if lo is not None else f"{r[k]:+.2f} [unbounded]"
    md = [{"pair": f"{C.short(r['treatment'])} vs {C.short(r['reference'])}",
           "d_acc": f"{r['d_acc_pts']:+.1f} [{r['d_acc_lo']:+.1f}, {r['d_acc_hi']:+.1f}]",
           "d_out": f"{r['d_out_tok']:+.0f}", "d_thought": f"{r['d_thought_tok']:+.0f}",
           "d_steps": f"{r['d_steps']:+.2f}", "e_out": ci(r, "elast_per100_out"),
           "e_thought": ci(r, "elast_per100_thought"), "e_step": ci(r, "elast_per_step")} for r in rows]
    with open(os.path.join(od, "elasticity.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(C.md_table(md, ["pair", "d_acc", "d_out", "d_thought", "d_steps", "e_out", "e_thought", "e_step"],
                           ["Pair", "Δ acc (pts) [95% CI]", "Δ output tok/q", "Δ Thought tok/q", "Δ steps/q",
                            "pts per 100 output tok", "pts per 100 Thought tok", "pts per step"]) + "\n")
    print(f"elasticity: {len(rows)} pairs -> {od}")


if __name__ == "__main__":
    main()
