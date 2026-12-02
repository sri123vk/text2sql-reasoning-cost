#!/usr/bin/env python3
"""Offline check 4: per-question oracle across the best v5 configurations (master agenda T2 / OP1a).

Runs (one greedy run each, same 398 questions, same order): v5_nothink_mem_ngram, v5_ugt_ngram,
v5_mem_ngram, v5_combo_ngram, v5_baseline.

  oracle accuracy        a perfect router picks, per question, a configuration that answers it
                         correctly (= share of questions that at least one run answers correctly)
  cheapest-correct cost  per question, the cost of the cheapest correct run; for a question no run
                         answers, the cheapest run (the router cannot do better than give up cheaply)
  realistic routers      learned on the design split, evaluated on heldout: the best configuration
                         per BIRD difficulty level, per database, and per (database, difficulty)

Cost units (per question): output tokens, LLM seconds (batched, 8 workers; see REPORT caveats),
and an illustrative API $ (1.00 / M uncached input, 0.10 / M cached input, 4.00 / M output).

Noise floor: an "oracle" over repeat runs of ONE configuration (v5_baseline + _o1 + _o2,
different question orders) shows how much of the headroom is run-to-run variance, not routing.

  python scripts/analysis/offline_checks/oracle_router.py
Outputs: results/analysis/offline_checks/oracle_router.json, oracle_router.md
"""
import os
from collections import defaultdict

import oc_common as C

RUNS = ["v5_nothink_mem_ngram", "v5_ugt_ngram", "v5_mem_ngram", "v5_combo_ngram", "v5_baseline"]
NOISE = {"v5_baseline x3 orders": ["v5_baseline", "v5_baseline_o1", "v5_baseline_o2"],
         "v5_combo_ngram x2 orders": ["v5_combo_ngram", "v5_combo_ngram_o1"],
         "v5_ugt_echo_ngram x3 orders": ["v5_ugt_echo_ngram", "v5_ugt_echo_ngram_o1", "v5_ugt_echo_ngram_o2"]}
COSTS = ("output_tok", "llm_s", "api_usd")


def per_question(run):
    out = {}
    for r in C.stream(os.path.join(C.RESULTS, "v5", run),
                      keep=["question_id", "db_id", "split", "difficulty", "steps", "correct", "online_score"]):
        s = r["steps"]
        pt = sum(x["llm"]["prompt_tokens"] for x in s)
        ct = sum(x["llm"]["cached_tokens"] or 0 for x in s)
        ot = sum(x["llm"]["completion_tokens"] for x in s)
        out[r["question_id"]] = {"db": r["db_id"], "split": r["split"], "diff": r["difficulty"],
                                 "correct": int(C.is_correct(r)), "output_tok": ot,
                                 "llm_s": sum(x["llm"]["latency_s"] for x in s),
                                 "api_usd": ((pt - ct) * 1.0 + ct * 0.1 + ot * 4.0) / 1e6}
    return out


def summarize(pq, runs, qids):
    res = {}
    for run in runs:
        res[run] = {"accuracy": C_mean(pq[run][q]["correct"] for q in qids),
                    **{c: C_mean(pq[run][q][c] for q in qids) for c in COSTS}}
    orc = {"accuracy": C_mean(max(pq[r][q]["correct"] for r in runs) for q in qids)}
    for c in COSTS:
        tot = []
        for q in qids:
            ok = [pq[r][q][c] for r in runs if pq[r][q]["correct"]]
            tot.append(min(ok) if ok else min(pq[r][q][c] for r in runs))
        orc[c] = C_mean(tot)
    res["ORACLE (any correct, cheapest correct)"] = orc
    # how many questions only one config solves, per config
    uniq = defaultdict(int)
    for q in qids:
        ok = [r for r in runs if pq[r][q]["correct"]]
        if len(ok) == 1:
            uniq[ok[0]] += 1
    res["_solved_by_exactly_one"] = dict(uniq)
    res["_solved_by_none"] = sum(1 for q in qids if not any(pq[r][q]["correct"] for r in runs))
    res["_solved_by_all"] = sum(1 for q in qids if all(pq[r][q]["correct"] for r in runs))
    return res


def C_mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def learned_router(pq, runs, key_fn, train, test, cost="output_tok"):
    """Per group (key_fn), pick the run with the highest design accuracy (ties: lower cost);
    unseen groups fall back to the best overall run on design."""
    def best(qs):
        return max(runs, key=lambda r: (C_mean(pq[r][q]["correct"] for q in qs),
                                        -C_mean(pq[r][q][cost] for q in qs)))
    overall = best(train)
    groups = defaultdict(list)
    for q in train:
        groups[key_fn(q)].append(q)
    pick = {g: best(qs) for g, qs in groups.items()}
    chosen = [(q, pick.get(key_fn(q), overall)) for q in test]
    return {"accuracy": C_mean(pq[r][q]["correct"] for q, r in chosen),
            **{c: C_mean(pq[r][q][c] for q, r in chosen) for c in COSTS},
            "picks": {str(g): r for g, r in sorted(pick.items(), key=lambda kv: str(kv[0]))}}


def main():
    needed = set(RUNS) | {r for v in NOISE.values() for r in v}
    pq = {r: per_question(r) for r in sorted(needed) if os.path.exists(os.path.join(C.RESULTS, "v5", r))}
    common = set.intersection(*[set(pq[r]) for r in RUNS])
    meta = pq[RUNS[0]]
    out = {"runs": RUNS}
    for split in ("heldout", "all", "design"):
        qids = sorted(q for q in common if split == "all" or meta[q]["split"] == split)
        out[split] = {"n": len(qids), "table": summarize(pq, RUNS, qids)}
        out[split]["noise_oracles"] = {}
        for name, rs in NOISE.items():
            if all(r in pq for r in rs):
                qq = [q for q in qids if all(q in pq[r] for r in rs)]
                s = summarize(pq, rs, qq)
                out[split]["noise_oracles"][name] = {
                    "single_run_acc": s[rs[0]]["accuracy"], "mean_run_acc": C_mean(s[r]["accuracy"] for r in rs),
                    "oracle_acc": s["ORACLE (any correct, cheapest correct)"]["accuracy"], "n": len(qq)}
    design = sorted(q for q in common if meta[q]["split"] == "design")
    held = sorted(q for q in common if meta[q]["split"] == "heldout")
    out["routers_design_to_heldout"] = {
        "by_difficulty": learned_router(pq, RUNS, lambda q: meta[q]["diff"], design, held),
        "by_db": learned_router(pq, RUNS, lambda q: meta[q]["db"], design, held),
        "by_db_difficulty": learned_router(pq, RUNS, lambda q: (meta[q]["db"], meta[q]["diff"]), design, held),
    }
    C.write_json(C.out_path("oracle_router.json"), out)

    lines = []
    for split in ("heldout", "all"):
        t = out[split]["table"]
        lines += [f"### {split} (n = {out[split]['n']})", "",
                  "| configuration | accuracy | output tok/q | LLM s/q | API $/1k q |", "|---|---|---|---|---|"]
        for k, v in t.items():
            if k.startswith("_"):
                continue
            lines.append(f"| {k} | {100 * v['accuracy']:.1f}% | {v['output_tok']:.0f} | {v['llm_s']:.2f} | "
                         f"{1000 * v['api_usd']:.3f} |")
        lines += ["", f"Solved by none: {t['_solved_by_none']}; by all five: {t['_solved_by_all']}; "
                  f"by exactly one: {t['_solved_by_exactly_one']}", ""]
        for name, v in out[split]["noise_oracles"].items():
            lines.append(f"Noise floor, {name} (n = {v['n']}): mean single-run accuracy {100 * v['mean_run_acc']:.1f}%, "
                         f"any-correct {100 * v['oracle_acc']:.1f}%")
        lines.append("")
    lines += ["### Realistic routers (design -> heldout)", "", "| router | accuracy | output tok/q | LLM s/q |", "|---|---|---|---|"]
    for k, v in out["routers_design_to_heldout"].items():
        lines.append(f"| {k} | {100 * v['accuracy']:.1f}% | {v['output_tok']:.0f} | {v['llm_s']:.2f} |")
    open(C.out_path("oracle_router.md"), "w", encoding="utf-8", newline="\n").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
