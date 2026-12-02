#!/usr/bin/env python3
"""Offline check 3: risk-controlled UGT thresholds from the design-split probe run.

theory.md R3. Data: results/v5/v5_ugt_probe/scored.jsonl.gz (always-think reference policy with
the 1-token next-action probe logged as steps[i].ugt_info; design split, 98 questions). A probe
record is (predicted action a, probability p, agreed), with `agreed` defined exactly as in
scripts/calibrate_ugt.py (submit: the next action is submit AND its query equals the last query
that returned rows).

Per action a and threshold tau (a step is gated iff p >= tau):

  Learn-then-Test, selective risk  R_sel(tau) = P(disagree | predicted a, p >= tau)
      H_tau: R_sel(tau) > alpha, binomial p-value P(Bin(n_tau, alpha) <= k_tau).
      Fixed-sequence testing from the highest tau downward at level delta; stop at the first
      non-rejection. tau_hat = the lowest rejected tau (1.01 = never gate if none is rejected).
      Guarantee: P(R_sel(tau_hat) > alpha) <= delta  (probes treated as exchangeable).
  Conformal risk control, marginal risk per question
      L_q(tau) = (#probes in q predicted a, p >= tau, disagree) / (#probes in q), in [0, 1],
      non-increasing in tau. tau_hat = the lowest grid tau such that for it and every higher
      grid tau, n/(n+1) * mean_q L_q + 1/(n+1) <= alpha. Guarantee: E[L_test(tau_hat)] <= alpha
      (questions exchangeable).

alpha in {0.02, 0.05, 0.10}; delta = 0.05 (and 0.10 for reference). The deployed thresholds are
0.85 for run_sql and describe/list, 1.01 (never) for submit (runs_v5/v5_ugt_probe/taus.json).

  python scripts/analysis/offline_checks/ugt_crc.py [--run results/v5/v5_ugt_probe] [--split design]
  On the BIRD-train corpus (chtc/runs_v7_train.txt):  --run runs_v7_train/v7t_ugt_probe_calib
      --split train_calib --tag v7t   (writes ugt_crc_v7t.json / .md)
Outputs: results/analysis/offline_checks/ugt_crc.json, ugt_crc.md
"""
import math
import os
from collections import defaultdict

import oc_common as C

RUN = os.path.join(C.RESULTS, "v5", "v5_ugt_probe")
GRID = [0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 0.97, 0.99, 0.995]
ACTIONS = ("list_tables", "describe_table", "run_sql", "submit")
DEPLOYED = {"list_tables": 0.85, "describe_table": 0.85, "run_sql": 0.85, "submit": 1.01}
ALPHAS = (0.02, 0.05, 0.10)
DELTAS = (0.05, 0.10)


def binom_cdf(k, n, p):
    if p <= 0:
        return 1.0
    if p >= 1:
        return 1.0 if k >= n else 0.0
    lc = lambda i: (math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
                    + i * math.log(p) + (n - i) * math.log1p(-p))
    return min(1.0, sum(math.exp(lc(i)) for i in range(min(k, n) + 1)))


def cp_upper(k, n, delta):
    """One-sided Clopper-Pearson upper bound at confidence 1 - delta."""
    if n == 0:
        return 1.0
    if k >= n:
        return 1.0
    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if binom_cdf(k, n, mid) > delta:
            lo = mid
        else:
            hi = mid
    return hi


def load(run=RUN, split="design"):
    """[(qid, [(action, p, agreed), ...])] for the questions of one split."""
    qs = []
    for r in C.stream(run, keep=["question_id", "split", "steps"]):
        if r["split"] != split:
            continue
        obs, last_ok = [], None
        for s in r["steps"]:
            info = s.get("ugt_info")
            if info and info.get("action"):
                act, p = info["action"], info["p"]
                if act == "submit":
                    agreed = s["action"] == "submit" and last_ok is not None and \
                        " ".join((s.get("arg") or "").split()) == " ".join(last_ok.split())
                else:
                    agreed = s["action"] == act
                obs.append((act, float(p), bool(agreed)))
            if s["action"] == "run_sql" and not s["tool"]["error"] and s["tool"]["n_rows"]:
                last_ok = s.get("arg") or ""
        qs.append((r["question_id"], obs))
    return qs


def ltt(rows, alpha, delta, skip_empty=False):
    """Fixed-sequence LTT from high tau to low. Returns (tau_hat, trace).
    skip_empty: a grid point with no gated probe in the sample is passed over (not a failure)."""
    tau_hat, trace = 1.01, []
    for tau in sorted(GRID, reverse=True):
        sel = [g for p, g in rows if p >= tau]
        n, k = len(sel), sum(1 for g in sel if not g)
        pval = binom_cdf(k, n, alpha) if n else 1.0
        trace.append({"tau": tau, "n": n, "disagree": k, "p_value": pval})
        if skip_empty and n == 0:
            continue
        if pval <= delta:
            tau_hat = tau
        else:
            break
    return tau_hat, trace


def ltt_bonferroni(rows, alpha, delta):
    """LTT with Bonferroni over the grid: every tau with p <= delta/|grid| is valid; take the lowest."""
    ok = []
    for tau in GRID:
        sel = [g for p, g in rows if p >= tau]
        n, k = len(sel), sum(1 for g in sel if not g)
        if n and binom_cdf(k, n, alpha) <= delta / len(GRID):
            ok.append(tau)
    return min(ok) if ok else 1.01


def n_needed(alpha, delta, rate):
    """Smallest number of gated probes that certifies R_sel <= alpha at level delta when the
    observed disagreement rate is `rate` (k = floor(rate * n))."""
    for n in range(1, 20001):
        if binom_cdf(int(rate * n), n, alpha) <= delta:
            return n
    return None


def crc(qs, act_set, alpha, per_action_denominator=False):
    """Conformal risk control on per-question marginal loss. Returns (tau_hat, {tau: bound}).
    Denominator: all probes of the question (default), or only its probes predicted in act_set."""
    n = len(qs)
    bound = {}
    for tau in GRID + [1.01]:
        losses = []
        for _, obs in qs:
            m = sum(1 for a, _, _ in obs if a in act_set) if per_action_denominator else len(obs)
            bad = sum(1 for a, p, g in obs if a in act_set and p >= tau and not g)
            losses.append(bad / m if m else 0.0)
        bound[tau] = n / (n + 1) * (sum(losses) / n) + 1 / (n + 1)
    tau_hat = 1.01
    for tau in sorted(GRID, reverse=True):
        if bound[tau] <= alpha:
            tau_hat = tau
        else:
            break
    return tau_hat, bound


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=RUN)
    ap.add_argument("--split", default="design")
    ap.add_argument("--tag", default="")
    a = ap.parse_args(argv)
    suffix = f"_{a.tag}" if a.tag else ""
    qs = load(a.run, a.split)
    probes = [(qid, a, p, g) for qid, obs in qs for a, p, g in obs]
    out = {"n_questions": len(qs), "n_probes": len(probes), "grid": GRID, "deployed": DEPLOYED,
           "per_action": {}, "pooled_non_submit": {}}
    groups = {a: {a} for a in ACTIONS}
    groups["pooled_non_submit"] = {"list_tables", "describe_table", "run_sql"}
    groups["explore(list+describe)"] = {"list_tables", "describe_table"}
    for name, aset in groups.items():
        rows = [(p, g) for _, a, p, g in probes if a in aset]
        dep = max(DEPLOYED[a] for a in aset)
        sel = [g for p, g in rows if p >= dep]
        k = sum(1 for g in sel if not g)
        res = {"probes": len(rows), "deployed_tau": dep,
               "at_deployed": {"gated": len(sel), "disagree": k,
                               "agreement": (1 - k / len(sel)) if sel else None,
                               "cp95_upper_sel_risk": cp_upper(k, len(sel), 0.05) if sel else None}}
        for alpha in ALPHAS:
            for delta in DELTAS:
                tau, trace = ltt(rows, alpha, delta)
                res[f"ltt_tau_alpha{alpha}_delta{delta}"] = tau
                res[f"ltt_skipempty_tau_alpha{alpha}_delta{delta}"] = ltt(rows, alpha, delta, skip_empty=True)[0]
                res[f"ltt_bonf_tau_alpha{alpha}_delta{delta}"] = ltt_bonferroni(rows, alpha, delta)
                if delta == 0.05:
                    res[f"ltt_trace_alpha{alpha}"] = trace
            tau_c, bound = crc(qs, aset, alpha)
            res[f"crc_tau_alpha{alpha}"] = tau_c
            res[f"crc_peraction_tau_alpha{alpha}"] = crc(qs, aset, alpha, per_action_denominator=True)[0]
            res[f"crc_bound_at_deployed_alpha{alpha}_ok"] = bound[dep] <= alpha if dep <= 1 else True
        res["crc_bound_by_tau"] = crc(qs, aset, 1.0)[1]
        if sel:
            # single pre-registered tau = deployed: p-value of H: R_sel(deployed) > alpha
            res["single_test_p_at_deployed"] = {a: binom_cdf(k, len(sel), a) for a in ALPHAS}
            rate = k / len(sel)
            res["gated_probes_needed_at_observed_rate"] = {a: n_needed(a, 0.05, rate) for a in ALPHAS}
        # gating rate that each choice would buy (share of this action's probes gated)
        res["gated_share_by_tau"] = {tau: (sum(1 for p, _ in rows if p >= tau) / len(rows)) if rows else None
                                     for tau in GRID}
        out["per_action"][name] = res
    C.write_json(C.out_path(f"ugt_crc{suffix}.json"), out)

    lines = [f"{a.split} probes: {out['n_questions']} questions, {out['n_probes']} probes.", "",
             "| action | probes | gated@deployed | disagree | CP95 upper (sel.) | " +
             " | ".join(f"LTT tau a={a}" for a in ALPHAS) + " | " +
             " | ".join(f"CRC tau a={a}" for a in ALPHAS) + " | CRC bound @deployed |",
             "|" + "---|" * (6 + 2 * len(ALPHAS))]
    for name, r in out["per_action"].items():
        d = r["at_deployed"]
        cb = r["crc_bound_by_tau"].get(r["deployed_tau"])
        lines.append("| " + " | ".join([
            name, str(r["probes"]), str(d["gated"]), str(d["disagree"]),
            f"{d['cp95_upper_sel_risk']:.3f}" if d["cp95_upper_sel_risk"] is not None else "-"]
            + [str(r[f"ltt_tau_alpha{a}_delta0.05"]) for a in ALPHAS]
            + [str(r[f"crc_tau_alpha{a}"]) for a in ALPHAS]
            + [f"{cb:.4f}" if cb is not None else "-"]) + " |")
    lines += ["", "CRC with the loss normalized by the question's probes of that action only: " + "; ".join(
        f"{name}: " + ", ".join(f"a={a}: {r[f'crc_peraction_tau_alpha{a}']}" for a in ALPHAS)
        for name, r in out["per_action"].items())]
    lines += ["", "Fixed-sequence LTT that passes over grid points with no gated probe (delta = 0.05): " + "; ".join(
        f"{name}: " + ", ".join(f"a={a}: {r[f'ltt_skipempty_tau_alpha{a}_delta0.05']}" for a in ALPHAS)
        for name, r in out["per_action"].items())]
    lines += ["", "LTT with Bonferroni over the 13-point grid (delta = 0.05): " + "; ".join(
        f"{name}: " + ", ".join(f"a={a}: {r[f'ltt_bonf_tau_alpha{a}_delta0.05']}" for a in ALPHAS)
        for name, r in out["per_action"].items())]
    lines += ["", "Gated probes needed to certify R_sel <= alpha at delta = 0.05 at the observed disagreement rate: " +
              "; ".join(f"{name}: " + ", ".join(f"a={a}: {v}" for a, v in r["gated_probes_needed_at_observed_rate"].items())
                        for name, r in out["per_action"].items() if "gated_probes_needed_at_observed_rate" in r)]
    lines += ["", "LTT: delta = 0.05, fixed sequence high -> low; 1.01 = never gate. "
              "CRC bound = n/(n+1) * mean loss + 1/(n+1)."]
    open(C.out_path(f"ugt_crc{suffix}.md"), "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
