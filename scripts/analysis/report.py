#!/usr/bin/env python3
"""Write results/analysis/REPORT.md from the outputs of the other analysis scripts.

Every number in the report is read from results/analysis/*; the prose around the tables
was written for the final v3/v4/v5 data (2026-12-01).
"""
import csv
import json
import os

import common as C


def rd(*p):
    with open(os.path.join(C.OUT, *p), encoding="utf-8") as f:
        return list(csv.DictReader(f))


def js(*p):
    return json.load(open(os.path.join(C.OUT, *p), encoding="utf-8"))


def f(x, d=1, pct=False, sign=False):
    if x in (None, "", "None"):
        return "–"
    x = float(x) * (100 if pct else 1)
    return f"{x:+.{d}f}" if sign else f"{x:.{d}f}"


def by(rows, k="run"):
    return {r[k]: r for r in rows}


def main():
    cost = by(rd("cost", "per_run.csv"))
    params = js("cost", "summary.json")["params"]
    be = rd("cost", "breakeven_summary.csv")
    par = rd("pareto", "pareto.csv")
    ela_md = open(os.path.join(C.OUT, "elasticity", "elasticity.md"), encoding="utf-8").read()
    roles = rd("characterization", "roles.csv")
    rep = by(rd("characterization", "repetition.csv"))
    agent = by(rd("characterization", "cross_agent.csv"))
    comp = rd("stats", "comparisons.csv")
    eq = rd("stats", "equivalence.csv")
    nf = rd("stats", "noise_floor.csv")
    ssum = js("stats", "summary.json")
    expo = rd("evo", "exposure.csv")
    paired = rd("evo", "stale_exposed_paired.csv")
    maint = rd("evo", "maintenance.csv")

    L = []
    w = L.append
    w("# Analysis layer: cost, Pareto frontier, reasoning elasticity, characterization, statistics, "
      "evolving-database safety\n")
    w("Regenerate everything with `python scripts/analysis/make_all.py` (deterministic; seeds fixed; "
      "B = 2000 bootstrap resamples). Inputs: `results/v{3,4,5}/<run>/scored.jsonl.gz`, queue logs, "
      "`results/v4/evo_*/maintain_log.jsonl`, `bird_meta/changes_v1.json`, and (for the content check of "
      "C4 only) the DuckDB files in `../bird_duckdb/duckdb`, replayed on temporary copies; the result is cached "
      "in `results/analysis/evo/fact_truth_cache.json`.\n")
    w("Unless stated otherwise: held-out split (300 questions), Qwen2.5-Coder-7B on one L4 with 8 databases "
      "in flight, 'LLM s' = sum of per-call latency per question (batch-dependent), accuracy = execution "
      "accuracy.\n")
    w(f"**Cost assumptions (parameters of `make_all.py`):** GPU g2-standard-4 (1x L4) on-demand at "
      f"${params['gpu_usd_per_hour']:.2f}/hour; token-priced view at ${params['api_in_usd_per_m']:.2f} per 1M "
      f"uncached input tokens, ${params['api_out_usd_per_m']:.2f} per 1M output tokens, cached input billed at "
      f"{100 * params['api_cached_factor']:.0f}% of the input price. The API prices are illustrative, not a quote "
      "for a specific provider; only ratios between configurations carry over.\n")

    # ------------------------------------------------------------------ C6
    w("## 1. Cost model (C6)\n")
    w("Files: `cost/per_run.csv` (all 56 runs), `cost/latency_fit.csv`, `cost/breakeven*.csv`, "
      "`cost/breakeven.png`.\n")
    w("Makespan is estimated three ways. **sim**: the run's databases are list-scheduled in subset order on 8 "
      "workers, each database taking the sum of its questions' wall time (this is how `run_agent.py` schedules "
      "them). **llm**: the same schedule using LLM seconds only (GPU-bound; removes database-side stalls). "
      "**log**: the interval between this run's start and the next start in the queue log (includes ~3 min of "
      "vLLM start-up plus scoring; an upper bound). $ per 1k = makespan / questions in the run (398) x 1000 x "
      "$/hour. All runs process the 98 design questions as well, so cost is per question over all 398.\n")
    head = ["v5/v5_baseline", "v5/v5_combo_ngram", "v5/v5_schema_combo_ngram", "v5/v5_mem_ngram", "v5/v5_ugt_ngram",
            "v5/v5_nothink_mem_ngram", "v4/v4_baseline", "v4/v4_baseline_ngram", "v4/v4_combo", "v4/v4_combo_ngram",
            "v4/v4_best", "v4/v4_best_ngram", "v4/v4_no_thoughts", "v4/v4_no_thoughts_ngram", "v3/baseline",
            "v3/baseline_nopc"]
    rows = []
    for k in head:
        r = cost[k]
        rows.append({"run": k, "acc": f(r["accuracy"], 1, True), "out": f(r["output_tok"], 0),
                     "unc": f(r["uncached_tok"], 0), "pr": f(r["prompt_tok"], 0), "llm": f(r["llm_s"], 1),
                     "sim": f(r["usd_per_1k_sim"], 3), "llmusd": f(r["usd_per_1k_llm"], 3),
                     "log": f(r["usd_per_1k_log"], 3), "api": f(r["usd_per_1k_api"], 2)})
    w(C.md_table(rows, ["run", "acc", "pr", "unc", "out", "llm", "sim", "llmusd", "log", "api"],
                 ["Run", "EX %", "Prompt tok/q", "Uncached prompt tok/q", "Output tok/q", "LLM s/q",
                  "$/1k (sim)", "$/1k (llm)", "$/1k (log)", "$/1k API view"]) + "\n")
    b, n = cost["v5/v5_baseline"], cost["v5/v5_nothink_mem_ngram"]
    u = cost["v5/v5_ugt_ngram"]
    w(f"- GPU cost per 1,000 questions falls from ${f(b['usd_per_1k_sim'], 2)} (v5 baseline) to "
      f"${f(n['usd_per_1k_sim'], 2)} for `v5_nothink_mem_ngram` "
      f"({f(100 * (float(n['usd_per_1k_sim']) / float(b['usd_per_1k_sim']) - 1), 0)}%) and "
      f"${f(u['usd_per_1k_sim'], 2)} for `v5_ugt_ngram` "
      f"({f(100 * (float(u['usd_per_1k_sim']) / float(b['usd_per_1k_sim']) - 1), 0)}%). The sim and log estimates "
      "agree to within the fixed start-up overhead for ordinary runs.\n")
    w(f"- In the token-priced view the saving is smaller (${f(b['usd_per_1k_api'], 2)} -> "
      f"${f(n['usd_per_1k_api'], 2)} and ${f(u['usd_per_1k_api'], 2)}), because n-gram speculative decoding cuts "
      "time but not tokens, and an API bills tokens. Speculation is a self-hosting saving only.\n")
    nt = cost["v4/v4_no_thoughts_ngram"]
    w(f"- Outliers: `v4_no_thoughts` and `v4_no_thoughts_ngram` have wall-time makespans of "
      f"{f(cost['v4/v4_no_thoughts']['makespan_sim_h'], 2)} h and {f(nt['makespan_sim_h'], 2)} h although their LLM "
      f"time is small ({f(nt['makespan_llm_h'], 2)} h GPU-bound): a database query that ignored the timeout and was "
      "re-run (fixed in v5; see results.md). Use the 'llm' column for these two.\n")
    w("- Prefix caching (v3 baseline vs baseline_nopc) is the largest single token-priced effect: uncached prompt "
      f"tokens {f(cost['v3/baseline_nopc']['uncached_tok'], 0)} -> {f(cost['v3/baseline']['uncached_tok'], 0)} per "
      f"question, API view ${f(cost['v3/baseline_nopc']['usd_per_1k_api'], 2)} -> "
      f"${f(cost['v3/baseline']['usd_per_1k_api'], 2)}.\n")

    w("### Latency model\n")
    w("Per LLM call: `latency_s = a + b x output_tokens + c x uncached_prompt_tokens` (OLS, all calls of the run).\n")
    fit_rows = []
    for k in ["v5/v5_baseline", "v4/v4_baseline", "v3/baseline", "v3/baseline_nopc", "v4/v4_combo",
              "v4/v4_baseline_ngram", "v5/v5_combo_ngram", "v5/v5_ugt_ngram", "v5/v5_nothink_mem_ngram",
              "v4/v4_baseline_submit_draft", "v4/v4_branch_on_error"]:
        r = cost[k]
        fit_rows.append({"run": k, "spec": r["spec"], "a": f(r["a_s"], 2), "b": f(r["b_ms_per_out_tok"], 1),
                         "c": f(r["c_ms_per_uncached_tok"], 3), "r2": f(r["r2"], 3), "n": r["n_calls"]})
    w(C.md_table(fit_rows, ["run", "spec", "a", "b", "c", "r2", "n"],
                 ["Run", "Spec.", "a (s)", "b (ms / output tok)", "c (ms / uncached prompt tok)", "R²", "calls"]) + "\n")
    nos = [r for r in cost.values() if r["spec"] == "none" and r["evo"] == "False"]
    bs = sorted(float(r["b_ms_per_out_tok"]) for r in nos)
    r2s = sorted(float(r["r2"]) for r in nos)
    w(f"- Without speculation, decoding dominates: b = {bs[len(bs) // 2]:.1f} ms per output token (median over "
      f"{len(nos)} non-evo runs without speculation; R² median {r2s[len(r2s) // 2]:.3f}), while an uncached prompt "
      "token costs ~0.2-0.4 ms, i.e. one output token costs as much as roughly 150-300 uncached prompt tokens. "
      "Reasoning cost is therefore an output-token problem; memory and caching matter mostly through the tokens "
      "and steps they remove.\n")
    w("- With n-gram speculation the per-token cost is lower and much less predictable (b ~20-47 ms, R² 0.3-0.8): "
      "acceptance depends on how much of the output is copied from the context. Runs whose calls are not plain "
      "decodes (submit_draft's prompt-logprob requests, branch_on_error's 4 parallel candidates) also fit "
      "poorly; their 'a/c' coefficients are not interpretable.\n")

    w("### Memory construction cost and break-even\n")
    w("Memory is built online from the agent's own tool results, so it costs no extra LLM calls; its cost is the "
      "longer prompt it adds and any behaviour change. The break-even curve plots, by question position within "
      "a database, the cumulative LLM seconds saved versus the reference (mean over the 11 databases; a "
      "database with fewer questions keeps its final total). Break-even = first position after which the "
      "cumulative saving stays positive.\n")
    w("![break-even](cost/breakeven.png)\n")
    be_rows = [{"pair": r["pair"], "kind": r["kind"], "bp": r["breakeven_question_pooled"] or "never",
                "bm": r["breakeven_question_median_db"] or "–",
                "nv": f"{r['dbs_never_breaking_even']}/{r['n_dbs']}", "def": f(r["max_deficit_s_per_db"], 1),
                "q1": f(r["first_question_extra_s"], 1, sign=True), "tot": f(r["total_saving_s_per_db"], 0),
                "pq": f(r["mean_saving_s_per_q"], 1)} for r in be]
    w(C.md_table(be_rows, ["pair", "kind", "bp", "bm", "nv", "def", "q1", "tot", "pq"],
                 ["Memory vs reference", "Kind", "Break-even question (pooled)", "Median DB break-even",
                  "DBs never even", "Max deficit (s/DB)", "Q1 extra LLM s", "Total saved (s/DB)",
                  "Saved per question (s)"]) + "\n")
    w("- In the clean pairs (memory is the only difference) memory pays for itself by the 1st-3rd question of a "
      "database (median database: 2nd-6th). The deficit before that is at most ~50 s per database and comes "
      "from trajectory divergence on the very first questions (the memory block is empty or tiny there), not "
      "from building the memory.\n")
    w("- Exceptions: `evo_stale` (memory never updated on a changing database) saves almost nothing in total and "
      "5 of 11 databases never break even (62 s saved per database in total vs 410 s for refresh); its cumulative saving peaks around question 30 and then erodes as "
      "the stale facts accumulate. Memory vs the full-schema prefix (v5) needs ~7 questions to win, since the "
      "schema prefix is itself a strong form of reuse.\n")
    w("- The whole-configuration curves (memory + short/no thoughts + loop stop + speculation vs baseline) are "
      "positive from question 1, because most of their saving does not depend on memory.\n")

    # ------------------------------------------------------------------ Pareto
    w("## 2. Pareto frontier\n")
    w("Files: `pareto/pareto.csv`, `pareto/pareto_llm_s.png`, `pareto/pareto_usd.png`. All 35 v4/v5 runs on "
      "the same 300 held-out questions (evolving-database runs, which have no evidence, and the design-only "
      "calibration run excluded). Whiskers: 95% intervals of each run's mean from one paired bootstrap (the same "
      "resampled questions for every run). $ uses the GPU-bound ('llm') makespan; its whisker scales the LLM-s "
      "interval.\n")
    w("![pareto LLM s](pareto/pareto_llm_s.png)\n")
    w("![pareto $](pareto/pareto_usd.png)\n")
    fr = [r for r in par if r["frontier_llm_s"] == "True" or r["frontier_usd"] == "True"]
    w(C.md_table([{"run": r["run"], "acc": f"{f(r['accuracy'], 1, True)} [{f(r['acc_lo'], 1, True)}, "
                                           f"{f(r['acc_hi'], 1, True)}]",
                   "llm": f"{f(r['llm_s'], 1)} [{f(r['llm_s_lo'], 1)}, {f(r['llm_s_hi'], 1)}]",
                   "usd": f(r["usd_per_1k"], 3), "out": f(r["output_tok"], 0),
                   "f1": "yes" if r["frontier_llm_s"] == "True" else "", "f2": "yes" if r["frontier_usd"] == "True" else ""}
                  for r in fr], ["run", "acc", "llm", "usd", "out", "f1", "f2"],
                 ["Run", "EX % [95% CI]", "LLM s/q [95% CI]", "$/1k (llm)", "Output tok/q", "Frontier (s)",
                  "Frontier ($)"]) + "\n")
    w("- The frontier is three v5 configurations: `v5_nothink_mem_ngram` (cheapest), `v5_mem_ngram`, and "
      "`v5_ugt_ngram` (most accurate); on the $ axis `v4_best` also sits on it (its 8-way schedule was slightly "
      "shorter). Every baseline, every echo/typed-thought variant and every other v4 "
      "configuration is dominated.\n")
    w("- Caveat: the accuracy whiskers of all frontier points overlap each other and most of the dominated "
      "cluster at 47-51%. The frontier is a statement about point estimates; along the accuracy axis only "
      "`v5_ugt_ngram` separates from the baselines after multiple-comparison correction (Section 5).\n")

    # ------------------------------------------------------------------ elasticity
    w("## 3. Reasoning elasticity of accuracy\n")
    w("File: `elasticity/elasticity.csv` / `.md`. Δ = treatment − reference on the same 300 questions. Thought "
      "tokens are counted with the Qwen2.5-Coder tokenizer on the parsed Thought text. Elasticity = Δaccuracy "
      "(points) per 100 output tokens, per 100 Thought tokens, and per step; 95% CI from a paired bootstrap of "
      "the ratio, 'unbounded' when the denominator's CI contains 0. Negative elasticity means fewer tokens "
      "came with higher accuracy.\n")
    w(ela_md + "\n")
    w("- Removing or shortening free-form thoughts is accuracy-neutral: short_thoughts (-166 output tok/q), "
      "no_thoughts (-417), no_thoughts_ngram (-392) all move accuracy by at most ±1 point with CIs about ±5; "
      "elasticity CIs straddle 0 (e.g. -0.24 [-1.41, +0.95] points per 100 tokens for no_thoughts). Roughly "
      "two thirds of a baseline's output tokens are Thought text that does not buy accuracy.\n")
    w("- The one place where *more* reasoning tokens buy accuracy is targeted: uncertainty-gated thinking vs no "
      "thinking (`v5_ugt_ngram` vs `v5_nothink_mem_ngram`) adds ~117 output tokens per question and gains +5.3 "
      "points (CI lower bound ~0), about +4.6 points per 100 output tokens. Thinking only when the next action "
      "is uncertain is worth far more per token than always thinking.\n")
    w("- Whole-configuration pairs (combo vs baseline) show negative elasticity (-1.6 to -2.7 points per 100 "
      "tokens): they cut tokens and gain accuracy at the same time, so the gain comes from memory/stop rules, "
      "not from reasoning less. Per-step elasticities are mostly unbounded because step counts barely change "
      "for thought-only interventions.\n")

    # ------------------------------------------------------------------ C1
    w("## 4. Characterization (C1)\n")
    w("Files: `characterization/roles.csv`, `repetition.csv`, `cross_agent.csv`, `roles.png`. All 398 questions "
      "per run. Roles are heuristic (see the script docstring); 'question interpretation' is the Thought of the "
      "first step, written before any observation.\n")
    w("![roles](characterization/roles.png)\n")
    rr_ = []
    for r in roles:
        rr_.append({"run": r["run"], "steps": f(r["steps_per_q"], 2), "out": f(r["out_tok_per_q"], 0),
                    "th": f(r["thought_share_of_output"], 0, True),
                    **{k: f(r[f"tok_{k}"], 0, True) for k in ["question_interpretation", "schema_exploration",
                                                               "value_probing", "join_path_discovery", "sql_drafting",
                                                               "repair", "submit"]}})
    w(C.md_table(rr_, ["run", "steps", "out", "th", "question_interpretation", "schema_exploration", "value_probing",
                       "join_path_discovery", "sql_drafting", "repair", "submit"],
                 ["Run", "Steps/q", "Output tok/q", "Thought %", "Interp. %", "Schema %", "Values %", "Join %",
                  "SQL draft %", "Repair %", "Submit %"]) + "\n")
    w("Shares are of output tokens; step shares and LLM-time shares are in `roles.csv`.\n")
    rp = []
    for k in [r["run"] for r in roles]:
        a, g = rep[k], agent[k]
        rp.append({"run": k, "id": f(a["identical_share"], 1, True), "near": f(a["near_identical_share"], 1, True),
                   "rtok": f(a["repeat_tok_share"], 1, True), "qrep": f(a["questions_with_repeat"], 0, True),
                   "der": f(a["fact_derivations_per_q"], 2), "xq": f(g["single_agent_redundant_share"], 0, True),
                   "xqt": f(a["cross_q_redundant_tok_share"], 1, True),
                   "own": f(g["agent_own_share"], 0, True), "sh": f(g["agent_shareable_share"], 0, True),
                   "oth": f(g["other_agent_earlier_share"], 0, True), "conc": f(g["agent_concurrent_share"], 0, True)})
    w(C.md_table(rp, ["run", "id", "near", "rtok", "qrep", "der", "xq", "xqt", "own", "sh", "oth", "conc"],
                 ["Run", "Identical repeated steps %", "Near-identical SQL %", "Output tok in repeats %",
                  "Questions with a repeat %", "Exploration facts derived /q", "…already derived by an earlier "
                  "question on the DB %", "Output tok re-deriving %", "8 agents: own earlier %",
                  "8 agents: only another agent earlier %", "8 agents: any other agent earlier %",
                  "8 agents: concurrent only %"]) + "\n")
    v5b = rep["v5/v5_baseline"]
    w(f"- Baseline (v5): {f(roles[2]['exploration_step_share'], 0, True)}% of steps and "
      f"{f(roles[2]['exploration_tok_share'], 0, True)}% of output tokens explore the schema/values/joins; "
      f"repair takes {f(roles[2]['tok_repair'], 0, True)}% of output tokens; "
      f"{f(roles[2]['thought_share_of_output'], 0, True)}% of all output tokens are Thought text.\n")
    w(f"- Within a question, {f(v5b['identical_share'], 0, True)}% of baseline steps exactly repeat an earlier "
      f"action and {f(v5b['near_identical_share'], 0, True)}% are near-identical SQL; together "
      f"{f(v5b['repeat_tok_share'], 0, True)}% of output tokens. Loop stop and memory cut exact repeats to "
      "~4-7%.\n")
    w(f"- Across questions on the same database, {f(agent['v5/v5_baseline']['single_agent_redundant_share'], 0, True)}% "
      "of the baseline's exploration fact derivations re-derive a fact an earlier question already found "
      f"({f(v5b['cross_q_redundant_tok_share'], 0, True)}% of all output tokens). This is the materialized-view "
      "opportunity: the same 'query' (describe table, list values, test a join) is recomputed from scratch. "
      "With memory the agent derives 0.6-0.8 facts per question (1.9 without thoughts) instead of ~3.1.\n")
    w(f"- Cross-agent potential (simulated: 8 agents splitting each database's questions round-robin, in "
      f"lockstep rounds): for the baseline, {f(agent['v5/v5_baseline']['other_agent_earlier_share'], 0, True)}% of "
      "fact derivations were already made by some other agent in an earlier round, but "
      f"{f(agent['v5/v5_baseline']['agent_own_share'], 0, True)}% were also already made by the same agent, so a "
      f"shared memory adds only {f(agent['v5/v5_baseline']['agent_shareable_share'], 0, True)}% on top of a "
      f"private per-agent memory (another {f(agent['v5/v5_baseline']['agent_concurrent_share'], 0, True)}% are "
      "derived concurrently and could only be shared with finer-grained publishing). For runs that already have "
      "memory, the residual derivations are more often new to the agent (own 15-42%), so sharing would cover "
      "31-37% of what remains. Cross-agent sharing is a second-order gain once per-database memory exists.\n")

    # ------------------------------------------------------------------ stats
    w("## 5. Statistics\n")
    w(f"Files: `stats/comparisons.csv` (all {ssum['n_comparisons']} accuracy comparisons: each run vs its version "
      "baseline and vs its version combo, evo runs vs evo_nomem, and the repeated-order pairs), "
      "`stats/equivalence.csv`, `stats/noise_floor.csv`.\n")
    w(f"- **Multiple comparisons:** {ssum['n_sig_raw']} of {ssum['n_comparisons']} comparisons have exact "
      f"McNemar p < 0.05 uncorrected; after Holm correction over the whole family, {ssum['n_sig_holm']} remain:\n")
    for run, ref, d, p in ssum["sig_holm"]:
        w(f"  - `{C.short(run)}` vs `{C.short(ref)}`: {d:+.1f} points, Holm p = {p:.4f}")
    w("")
    w("  The +13.0-point gain of `v5_ugt_ngram` over the v5 baseline is the only positive accuracy claim that "
      "survives correction; v5_combo_ngram, v5_mem_ngram, v5_nothink_mem_ngram (+7.7 to +8.7) and all v4 gains "
      "do not (raw p 0.005-0.07, Holm p >= 0.44). The two echo variants are significantly *worse* than combo.\n")
    w("- **Database-cluster bootstrap:** resampling the 11 databases instead of questions widens CIs for "
      "memory configurations (e.g. v5_ugt_ngram vs baseline: iid 95% CI vs cluster 95% CI below) because memory "
      "makes questions within a database dependent.\n")
    sel = [r for r in comp if (r["run"], r["reference"]) in {
        ("v5/v5_ugt_ngram", "v5/v5_baseline"), ("v5/v5_nothink_mem_ngram", "v5/v5_baseline"),
        ("v5/v5_mem_ngram", "v5/v5_baseline"), ("v5/v5_combo_ngram", "v5/v5_baseline"),
        ("v5/v5_ugt_ngram", "v5/v5_combo_ngram"), ("v4/v4_combo", "v4/v4_baseline"), ("v4/v4_best", "v4/v4_baseline"),
        ("v4/v4_combo_trust", "v4/v4_combo"), ("v4/evo_refresh", "v4/evo_nomem"), ("v3/db_memory_noev", "v3/baseline_noev")}]
    w(C.md_table([{"pair": f"{C.short(r['run'])} vs {C.short(r['reference'])}", "d": f(r["diff_pts"], 1, sign=True),
                   "iid": f"[{f(r['iid_lo'], 1, sign=True)}, {f(r['iid_hi'], 1, sign=True)}]",
                   "cl": f"[{f(r['cluster_lo'], 1, sign=True)}, {f(r['cluster_hi'], 1, sign=True)}]",
                   "fl": f"+{r['flips_up']}/-{r['flips_down']}", "p": f(r["mcnemar_p"], 4), "h": f(r["holm_p"], 3)}
                  for r in sel], ["pair", "d", "iid", "cl", "fl", "p", "h"],
                 ["Comparison", "Δ EX (pts)", "iid 95% CI", "DB-cluster 95% CI", "Flips", "McNemar p",
                  "Holm p"]) + "\n")
    w("- **Equivalence (TOST, margin ±3 points, α = 0.05):** 'accuracy unchanged' can be *claimed* only if the "
      "90% CI of the paired difference lies inside ±3 points.\n")
    w(C.md_table([{"pair": f"{C.short(r['run'])} vs {C.short(r['reference'])}", "d": f(r["diff_pts"], 1, sign=True),
                   "ci": f"[{f(r['tost90_lo'], 1, sign=True)}, {f(r['tost90_hi'], 1, sign=True)}]",
                   "p": f(r["tost_p"], 3), "eq": "yes" if r["equivalent_iid"] == "True" else "no",
                   "cl": f"[{f(r['cluster90_lo'], 1, sign=True)}, {f(r['cluster90_hi'], 1, sign=True)}]",
                   "eqc": "yes" if r["equivalent_cluster"] == "True" else "no"} for r in eq],
                 ["pair", "d", "ci", "p", "eq", "cl", "eqc"],
                 ["Comparison", "Δ EX (pts)", "90% CI (iid)", "TOST p", "Equivalent (iid)", "90% CI (DB cluster)",
                  "Equivalent (cluster)"]) + "\n")
    eqs = ", ".join(f"`{C.short(a)}` vs `{C.short(b)}`" for a, b in ssum["equivalent_iid"])
    w(f"- Only {ssum['n_equivalent_iid']} comparisons in the whole family establish equivalence within ±3 points: "
      f"{eqs}; i.e. n-gram speculation (lossless by design), branch_on_error and submit_draft leave combo's "
      "accuracy unchanged. None of the 'no accuracy change' readings for short_thoughts, loop_stop, db_memory, "
      "no_thoughts, prefix caching off or the headline configurations vs combo is *demonstrated* at ±3 "
      "points (loop_stop vs baseline passes only with the database-cluster CI): with 300 questions and 20-100 discordant pairs the 90% CI is ±3-5 points wide. They should be "
      "phrased as 'no detectable change' (with the CI), not 'unchanged'. A ±5-point margin would be met by several (short_thoughts, db_memory, v5_nothink_mem_ngram and v4_best_ngram vs combo).\n")
    w("### Noise floor (repeated question orders)\n")
    w(C.md_table([{"pair": f"{C.short(r['a'])} vs {C.short(r['b'])}", "a": f(r["acc_a"], 1, True),
                   "b": f(r["acc_b"], 1, True), "d": f(r["diff_pts"], 1, sign=True),
                   "ag": f(r["agreement"], 0, True), "dis": r["discordant"], "p": f(r["mcnemar_p"], 3),
                   "l": f"{f(r['llm_s_a'], 1)} / {f(r['llm_s_b'], 1)}"} for r in nf],
                 ["pair", "a", "b", "d", "ag", "dis", "p", "l"],
                 ["Repeat pair", "EX a %", "EX b %", "Δ (pts)", "Per-question agreement %", "Discordant",
                  "McNemar p", "LLM s/q a / b"]) + "\n")
    w("- Baseline orders differ by up to 3.0 points (42.3-45.3%) with 7-8% of questions flipping; combo_ngram is "
      "identical in accuracy across two orders but still flips 19% of questions (58 discordant), so "
      "aggregate stability hides per-question churn. LLM time is stable to <1 s/q (baseline) and 0.15 s/q "
      "(combo).\n")
    w("- The echo variant is order-unstable: order 0 is 10-11 points below orders 1 and 2 (McNemar p < 0.003), "
      "so its single-order result is not a property of the mechanism. Treat single-run differences below ~4 "
      "points as noise, and note that memory configurations can have larger order effects than the baseline.\n")

    # ------------------------------------------------------------------ evo
    w("## 6. Evolving-database safety (C4)\n")
    w("Files: `evo/exposure.csv`, `evo/stale_exposed_paired.csv`, `evo/maintenance.csv`, `evo/per_question.csv`. "
      "No evidence; 96 changes (45 row deletes, 30 column renames, 21 value recodes) applied between questions; "
      "answers scored on the database version they were asked on.\n")
    w("Two definitions of a stale fact shown to the agent: **dependency-stale** (affected by an applied change "
      "according to the maintenance layer's dependency keys and not refreshed since) and **content-invalid** "
      "(re-running the fact's defining query on the replayed database at the question's version gives a different "
      "answer than at the version the fact was produced on).\n")
    er = []
    for r in expo:
        if r["split"] != "heldout":
            continue
        er.append({"run": r["run"], "acc": f(r["accuracy"], 1, True), "llm": f(r["llm_s_per_q"], 1),
                   "fs": f(r["facts_shown_per_q"], 1), "ck": f(r["checked_facts_per_q"], 1),
                   "dep": f(r["dep_stale_facts_per_q"], 2), "inv": f(r["inv_stale_facts_per_q"], 2),
                   "ex": f(r["inv_exposed_share"], 0, True), "w": f(r["wrong_per_10k"], 0),
                   "ew": f(r["inv_exposed_wrong_per_10k"], 0), "eow": f(r["inv_exposed_or_wrong_per_10k"], 0)})
    w(C.md_table(er, ["run", "acc", "llm", "fs", "ck", "dep", "inv", "ex", "w", "ew", "eow"],
                 ["Run (held-out 300)", "EX %", "LLM s/q", "Facts shown /q", "…checked vs replay /q",
                  "Dependency-stale shown /q", "Content-invalid shown /q", "Questions exposed (invalid) %",
                  "Wrong /10k", "Exposed & wrong /10k", "Exposed or wrong /10k"]) + "\n")
    st_ = next(r for r in expo if r["run"] == "v4/evo_stale" and r["split"] == "heldout")
    w(f"- Never-updated memory (`evo_stale`) shows {f(st_['dep_stale_facts_per_q'], 1)} dependency-stale facts "
      f"per question, of which {f(st_['inv_stale_facts_per_q'], 2)} are actually invalid; "
      f"{f(st_['inv_exposed_share'], 0, True)}% of held-out questions saw at least one invalid fact. Counting a "
      "question as unsafe if it was wrong *or* exposed, that is "
      f"{f(st_['inv_exposed_or_wrong_per_10k'], 0)} per 10,000 queries vs {f(st_['wrong_per_10k'], 0)} wrong alone.\n")
    w("- All maintained policies (flush, invalidate, refresh, refresh+grouped) show **zero** dependency-stale and "
      "zero content-invalid facts. For refresh this is a real check, not a tautology: ~10 facts per question "
      "were produced on an earlier database version and re-verified against the replayed database, and none had "
      "changed without the dependency tracker catching it.\n")
    ps = {r["run"]: r for r in paired if r["split"] == "heldout"}
    w(f"- Effect of exposure, paired on the {ps['v4/evo_stale']['n_questions']} held-out questions where "
      f"`evo_stale` showed invalid facts: evo_stale {f(ps['v4/evo_stale']['accuracy'], 1, True)}% vs "
      f"evo_refresh {f(ps['v4/evo_refresh']['accuracy'], 1, True)}% (McNemar p = "
      f"{f(ps['v4/evo_refresh']['mcnemar_p_vs_stale'], 3)}), evo_invalidate "
      f"{f(ps['v4/evo_invalidate']['accuracy'], 1, True)}% (p = {f(ps['v4/evo_invalidate']['mcnemar_p_vs_stale'], 3)}), "
      f"evo_nomem {f(ps['v4/evo_nomem']['accuracy'], 1, True)}% (p = {f(ps['v4/evo_nomem']['mcnemar_p_vs_stale'], 2)}). "
      "Stale memory costs ~5-7 points against maintained memory on exactly the exposed questions (uncorrected; "
      "the exposed set was chosen from evo_stale's own prompts, not from its outcomes). The unpaired comparison "
      f"inside evo_stale (exposed {f(st_['inv_acc_exposed'], 1, True)}% vs not {f(st_['inv_acc_not_exposed'], 1, True)}%) "
      "is confounded by position: exposure only happens later in a database's sequence.\n")
    mr = [{"run": r["run"], "pol": r["policy"], "lay": r["layout"], "fb": f(r["facts_before_per_change"], 1),
           "aff": f(r["affected_per_change"], 2), "ref": f(r["refreshed_per_change"], 2),
           "dr": f(r["dropped_per_change"], 2), "un": f(r["unchanged_per_change"], 2),
           "ms": f(r["maint_ms_per_change"], 2), "sh": f"{100 * float(r['maint_share_of_llm_time']):.4f}%"} for r in maint]
    w(C.md_table(mr, ["run", "pol", "lay", "fb", "aff", "ref", "dr", "un", "ms", "sh"],
                 ["Run", "Policy", "Layout", "Facts in store", "Affected /change", "Refreshed /change",
                  "Dropped /change", "Verified unchanged /change", "Maintenance ms /change",
                  "Maintenance / LLM time"]) + "\n")
    w("- Refresh costs ~10 ms of database time per change (re-running ~2.5 defining queries, of which ~80% "
      "return the same answer), i.e. <0.01% of the run's LLM time. Recomputing the view is essentially free "
      "compared with letting the agent re-derive the facts: flush keeps fewer facts (7.0 vs 12.3 in store per "
      "change) and pays for it in LLM time (37.0 vs 31.3 s per question; Section 1 break-even table).\n")

    # ------------------------------------------------------------------ caveats
    w("## Caveats\n")
    w("- **Single runs.** Except the repeated orders (v5_baseline x3, v5_combo_ngram x2, v5_ugt_echo_ngram x3, "
      "v3 baseline x2), every condition ran once, including the two headline configurations `v5_ugt_ngram` and "
      "`v5_nothink_mem_ngram`. The noise floor shows ~3 points between orders for the baseline and ~11 for an "
      "unstable memory variant.\n")
    w("- **Batch-dependent latency.** LLM seconds and every $ figure come from 8 databases sharing one L4; per-call "
      "latency depends on what else is in the batch, and the n-gram speedup is larger at batch 1 (1.74x) than at "
      "batch 8 (1.41x). Output tokens are the batch-independent cost measure and are reported next to time. "
      "Makespan is reconstructed (sim/llm) or bounded (log), not metered.\n")
    w("- **Post-hoc conditions.** combo (v3), v4_best*, v4_no_thoughts_ngram were defined after seeing results; "
      "some v4 thresholds were motivated by held-out v3 traces (results.md). Elasticity pairs and break-even "
      "pairs were chosen after the runs. Holm correction covers the comparison family listed in "
      "`stats/comparisons.csv`, not every comparison one could make.\n")
    w("- **Heuristic labels.** Step roles, near-identical repeats (difflib ≥ 0.9), fact keys and join-condition "
      "parsing are regex/heuristic; the cross-agent numbers are a simulation over single-agent trajectories "
      "(sharing would change the trajectories themselves).\n")
    w("- **Equivalence.** TOST uses a normal approximation on paired 0/1 differences; the cluster version uses 11 "
      "databases, which is a small number of clusters for a percentile bootstrap.\n")
    w("- **Content check.** The replay uses the local DuckDB copies (`../bird_duckdb`), assumed identical to the "
      "VM copies; a fact counts as invalid only when its defining query's answer changed between the version it "
      "was produced on and the version it was shown on, so facts that were wrong from the start (e.g. the "
      "v4 badges.UserId = users.AccountId join) are not counted.\n")
    w("- **API view.** Prices are placeholders; speculation and batching savings do not exist under per-token "
      "billing, and API providers' cache discounts and minimum cacheable prefix lengths differ.\n")

    with open(os.path.join(C.OUT, "REPORT.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L) + "\n")
    print(f"report -> {os.path.join(C.OUT, 'REPORT.md')}")


if __name__ == "__main__":
    main()
