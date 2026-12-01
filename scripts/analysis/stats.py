#!/usr/bin/env python3
"""Statistics for accuracy claims (held-out 300 questions).

For every accuracy comparison in the family (each run vs its version's baseline, each
run vs its version's combo, evolving-database runs vs evo_nomem, and the repeated-order
noise pairs):
  - paired difference with iid question-bootstrap 95% CI
  - database-cluster bootstrap 95% CI (resample the 11 databases; memory makes questions
    within a database dependent)
  - exact McNemar p and Holm-adjusted p over the whole family
  - TOST equivalence (margin +/-3 points, alpha 0.05): normal-approximation p and the 90%
    CI, plus the cluster-bootstrap 90% CI; "equivalent" only if the 90% CI lies inside
    the margin.
Noise floor from the repeated question orders.

Outputs (results/analysis/stats/): comparisons.csv, equivalence.csv, noise_floor.csv, summary.json
"""
import argparse
import itertools
import os

import common as C

MARGIN = 0.03
HEADLINE = ["v5/v5_ugt_ngram", "v5/v5_nothink_mem_ngram", "v5/v5_mem_ngram", "v5/v5_combo_ngram",
            "v5/v5_schema_combo_ngram", "v4/v4_combo", "v4/v4_combo_ngram", "v4/v4_baseline_ngram",
            "v4/v4_best", "v4/v4_best_ngram", "v4/v4_no_thoughts_ngram", "v3/short_thoughts", "v3/loop_stop",
            "v3/db_memory", "v3/db_memory_prefix", "v3/combo", "v3/baseline_nopc", "v4/evo_refresh"]
REPEATS = [["v5/v5_baseline", "v5/v5_baseline_o1", "v5/v5_baseline_o2"],
           ["v5/v5_combo_ngram", "v5/v5_combo_ngram_o1"],
           ["v5/v5_ugt_echo_ngram", "v5/v5_ugt_echo_ngram_o1", "v5/v5_ugt_echo_ngram_o2"],
           ["v3/baseline", "v3/baseline_rep"]]


def family():
    runs = C.all_runs()
    pairs = []
    for k, i in runs.items():
        if i["name"] == "v5_ugt_probe":
            continue
        v = i["version"]
        if i["evo"]:
            if k != C.EVO_BASE:
                pairs.append((k, C.EVO_BASE, "vs evo_nomem"))
            continue
        if k == "v3/db_memory_noev":
            pairs.append((k, "v3/baseline_noev", "vs baseline"))
            continue
        if k == "v3/baseline_noev":
            continue
        if k != C.BASELINE[v]:
            pairs.append((k, C.BASELINE[v], "vs baseline"))
        if k not in (C.COMBO[v], C.BASELINE[v]):
            pairs.append((k, C.COMBO[v], "vs combo"))
    for grp in REPEATS:
        for a, b in itertools.combinations(grp, 2):
            if (b, a, "vs baseline") not in pairs and (a, b, "vs baseline") not in pairs:
                pairs.append((b, a, "repeat"))
    return pairs


def compare(a, b, label):
    qs = C.common_heldout(a, b)
    ha, hb = C.heldout(a), C.heldout(b)
    xa = [ha[q]["correct"] for q in qs]
    xb = [hb[q]["correct"] for q in qs]
    d = [p - q for p, q in zip(xa, xb)]
    dbs = [ha[q]["db"] for q in qs]
    lo, hi = C.paired_boot(d)
    clo, chi = C.cluster_boot(d, dbs)
    c90lo, c90hi = C.cluster_boot(d, dbs, alpha=0.10)
    bpos = sum(1 for x in d if x > 0)
    bneg = sum(1 for x in d if x < 0)
    p_t, t_lo, t_hi = C.tost(d, MARGIN)
    return {"run": a, "reference": b, "family": label, "n": len(qs),
            "acc_run": C.mean(xa), "acc_ref": C.mean(xb), "diff_pts": 100 * C.mean(d),
            "iid_lo": 100 * lo, "iid_hi": 100 * hi, "cluster_lo": 100 * clo, "cluster_hi": 100 * chi,
            "flips_up": bpos, "flips_down": bneg, "mcnemar_p": C.mcnemar_exact(bpos, bneg),
            "tost_p": p_t, "tost90_lo": 100 * t_lo, "tost90_hi": 100 * t_hi,
            "cluster90_lo": 100 * c90lo, "cluster90_hi": 100 * c90hi,
            "equivalent_iid": t_lo > -MARGIN and t_hi < MARGIN,
            "equivalent_cluster": c90lo > -MARGIN and c90hi < MARGIN,
            "llm_s_run": C.mean(ha[q]["llm_s"] for q in qs), "llm_s_ref": C.mean(hb[q]["llm_s"] for q in qs)}


def noise_floor():
    rows = []
    for grp in REPEATS:
        accs = [C.mean(m["correct"] for m in C.heldout(k).values()) for k in grp]
        llm = [C.mean(m["llm_s"] for m in C.heldout(k).values()) for k in grp]
        for a, b in itertools.combinations(grp, 2):
            qs = C.common_heldout(a, b)
            ha, hb = C.heldout(a), C.heldout(b)
            agree = C.mean(1 if ha[q]["correct"] == hb[q]["correct"] else 0 for q in qs)
            up = sum(1 for q in qs if ha[q]["correct"] > hb[q]["correct"])
            dn = sum(1 for q in qs if ha[q]["correct"] < hb[q]["correct"])
            rows.append({"group": grp[0], "a": a, "b": b, "acc_a": C.mean(ha[q]["correct"] for q in qs),
                         "acc_b": C.mean(hb[q]["correct"] for q in qs),
                         "diff_pts": 100 * (C.mean(ha[q]["correct"] for q in qs) - C.mean(hb[q]["correct"] for q in qs)),
                         "agreement": agree, "discordant": up + dn, "mcnemar_p": C.mcnemar_exact(up, dn),
                         "llm_s_a": C.mean(ha[q]["llm_s"] for q in qs), "llm_s_b": C.mean(hb[q]["llm_s"] for q in qs),
                         "group_acc_range_pts": 100 * (max(accs) - min(accs)),
                         "group_llm_s_range": max(llm) - min(llm)})
    return rows


def main(argv=None):
    argparse.ArgumentParser().parse_args(argv)
    od = C.out_dir("stats")
    rows = [compare(a, b, lab) for a, b, lab in family()]
    adj = C.holm([r["mcnemar_p"] for r in rows])
    for r, p in zip(rows, adj):
        r["holm_p"] = p
        r["significant_holm"] = p < 0.05
        r["significant_raw"] = r["mcnemar_p"] < 0.05
    C.write_csv(os.path.join(od, "comparisons.csv"), rows)
    eq = [r for r in rows if r["run"] in HEADLINE and r["family"] in ("vs baseline", "vs combo", "vs evo_nomem")]
    C.write_csv(os.path.join(od, "equivalence.csv"), eq,
                ["run", "reference", "n", "acc_run", "acc_ref", "diff_pts", "tost90_lo", "tost90_hi", "tost_p",
                 "equivalent_iid", "cluster90_lo", "cluster90_hi", "equivalent_cluster", "mcnemar_p", "holm_p"])
    nf = noise_floor()
    C.write_csv(os.path.join(od, "noise_floor.csv"), nf)
    C.write_json(os.path.join(od, "summary.json"), {
        "n_comparisons": len(rows), "n_sig_raw": sum(r["significant_raw"] for r in rows),
        "n_sig_holm": sum(r["significant_holm"] for r in rows),
        "sig_holm": [(r["run"], r["reference"], round(r["diff_pts"], 1), r["holm_p"]) for r in rows
                     if r["significant_holm"]],
        "n_equivalent_iid": sum(r["equivalent_iid"] for r in rows),
        "equivalent_iid": [(r["run"], r["reference"]) for r in rows if r["equivalent_iid"]],
        "margin_pts": 100 * MARGIN})
    print(f"stats: {len(rows)} comparisons, {sum(r['significant_holm'] for r in rows)} significant after Holm "
          f"({sum(r['significant_raw'] for r in rows)} raw) -> {od}")


if __name__ == "__main__":
    main()
