#!/usr/bin/env python3
"""Offline check 5: k-bounded staleness of the fact board, simulated on the evo_stale trajectory.

theory.md R4 (Propositions 4a/4b, Theorem 4c; validation "No GPU"). Input from dep_key_replay.py
(run it first): for v4/evo_stale (no maintenance) the facts shown to the agent at every question
(the rebuilt memory block, which matched the recorded memory_prefix), and for every stored fact
the database versions at which a change falsified it (validity before vs after the change, the
evo_safety.py notion). Admission versions come from dep_pairs_evo_stale.csv.gz.

Policy k: a fact read at version v that was last validated at u is revalidated first (re-run its
defining query, cost c_val) if v - u > k; otherwise it is served as is, and the read is stale if a
falsifying change happened in (u, v]. k = 0 is synchronous maintenance (refresh), k = inf is
evo_stale. After a revalidation the fact counts as fresh as of v (approximation: the refreshed
text is assumed to be falsified by the same later changes as the old text).

Reported per k: stale reads per question, share of questions with >= 1 stale read, revalidations
per question, and the share of stale reads that are in the lineage L(pred_sql) of the submitted
query (table/column names of the fact occur in it): commit-time validation (Theorem 4c) would
catch those; the rest are steering-only exposure. Proposition 4a's prediction (per-kind hazard
h = falsifications / (fact x change) pairs, P(stale) = 1 - (1 - h)^age) is compared with the
simulated count. The k = inf count is cross-checked against evo_safety.py's content-invalid
facts per question (results/analysis/evo/exposure.csv, computed from fact_truth_cache.json).

  python scripts/analysis/offline_checks/staleness_sim.py
Outputs: results/analysis/offline_checks/staleness_sim.json, staleness_sim.md
"""
import csv
import gzip
import json
import math
import os
import re
from collections import defaultdict

import oc_common as C

KS = (0, 1, 2, 4, 8, math.inf)
C_VAL_MS = 4.0  # theory.md R4: ~4 ms DB time per revalidation


def in_lineage(kind, cols, fid, sql):
    s = sql.lower()
    words = set(re.findall(r"[a-z0-9_]+", s.replace('"', " ").replace("`", " ")))
    if kind == "values" or kind == "join":
        return bool(cols) and all(c in words or c in s for _, c in cols)
    if kind == "schema":
        return fid.split(":", 1)[1].lower() in words
    return False  # tables / failure facts only steer


def main():
    d = json.load(open(C.out_path("stale_events_evo_stale.json"), encoding="utf-8"))
    events = {k: sorted(v) for k, v in d["events"].items()}
    shown = d["shown"]
    admitted, pairs_by_kind, ev_by_kind = {}, defaultdict(int), defaultdict(int)
    with gzip.open(C.out_path("dep_pairs_evo_stale.csv.gz"), "rt", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            admitted.setdefault(f"{r['db']}|{r['fid']}", int(r["admitted_v"]))
            pairs_by_kind[r["kind"]] += 1
            ev_by_kind[r["kind"]] += r["valid_changed"] == "True"
    hazard = {k: ev_by_kind[k] / pairs_by_kind[k] for k in pairs_by_kind}

    out = {"hazard_per_change_by_kind": hazard, "pairs_by_kind": dict(pairs_by_kind),
           "falsifications_by_kind": dict(ev_by_kind), "n_questions": len(shown), "by_k": {}}
    for k in KS:
        last = {}
        stale = reval = lineage = pred = 0.0
        exposed_q = 0
        by_kind = defaultdict(int)
        for q in shown:
            qs = 0
            for fid, kind, cols in zip(q["chosen"], q["kinds"], q["cols"]):
                key = f"{q['db']}|{fid}"
                u = last.get(key, admitted.get(key, q["version"]))
                v = q["version"]
                if v - u > k:
                    reval += 1
                    last[key] = v
                    continue
                last.setdefault(key, u)
                h = hazard.get(kind, 0.0)
                pred += 1 - (1 - h) ** (v - u)
                if any(u < e <= v for e in events.get(key, [])):
                    stale += 1
                    qs += 1
                    by_kind[kind] += 1
                    lineage += in_lineage(kind, cols, fid, q["pred_sql"])
            exposed_q += qs > 0
        n = len(shown)
        out["by_k"]["inf" if k == math.inf else str(k)] = {
            "stale_reads_per_q": stale / n, "exposed_share": exposed_q / n,
            "revalidations_per_q": reval / n, "reval_db_ms_per_q": C_VAL_MS * reval / n,
            "prop4a_predicted_stale_per_q": pred / n,
            "stale_in_lineage_share": (lineage / stale) if stale else None,
            "stale_by_kind": dict(by_kind)}
    # cross-check: evo_safety content-invalid shown facts per question for evo_stale
    try:
        for r in csv.DictReader(open(os.path.join(C.RESULTS, "analysis", "evo", "exposure.csv"), encoding="utf-8")):
            if r["run"] == "v4/evo_stale" and r["split"] == "all":
                out["evo_safety_inv_stale_facts_per_q"] = float(r["inv_stale_facts_per_q"])
                out["evo_safety_inv_exposed_share"] = float(r["inv_exposed_share"])
    except (OSError, KeyError):
        pass
    C.write_json(C.out_path("staleness_sim.json"), out)
    lines = ["| k | stale reads/q | questions exposed | revalidations/q | reval DB ms/q | Prop. 4a predicted stale/q | stale in L(pred_sql) |",
             "|---|---|---|---|---|---|---|"]
    for k, r in out["by_k"].items():
        lin = "-" if r["stale_in_lineage_share"] is None else f"{100 * r['stale_in_lineage_share']:.0f}%"
        lines.append(f"| {k} | {r['stale_reads_per_q']:.3f} | {100 * r['exposed_share']:.1f}% | "
                     f"{r['revalidations_per_q']:.2f} | {r['reval_db_ms_per_q']:.1f} | "
                     f"{r['prop4a_predicted_stale_per_q']:.3f} | {lin} |")
    lines += ["", "Per-change falsification hazard by fact kind: " +
              ", ".join(f"{k} {v:.3f} ({ev_by_kind[k]}/{pairs_by_kind[k]})" for k, v in sorted(hazard.items()))]
    if "evo_safety_inv_stale_facts_per_q" in out:
        lines.append(f"evo_safety.py (fact_truth_cache) content-invalid shown facts/q for evo_stale: "
                     f"{out['evo_safety_inv_stale_facts_per_q']:.3f} (exposed share "
                     f"{100 * out['evo_safety_inv_exposed_share']:.1f}%)")
    open(C.out_path("staleness_sim.md"), "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
