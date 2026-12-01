# Analysis layer: cost, Pareto frontier, reasoning elasticity, characterization, statistics, evolving-database safety

Regenerate everything with `python scripts/analysis/make_all.py` (deterministic; seeds fixed; B = 2000 bootstrap resamples). Inputs: `results/v{3,4,5}/<run>/scored.jsonl.gz`, queue logs, `results/v4/evo_*/maintain_log.jsonl`, `bird_meta/changes_v1.json`, and (for the content check of C4 only) the DuckDB files in `../bird_duckdb/duckdb`, replayed on temporary copies; the result is cached in `results/analysis/evo/fact_truth_cache.json`.

Unless stated otherwise: held-out split (300 questions), Qwen2.5-Coder-7B on one L4 with 8 databases in flight, 'LLM s' = sum of per-call latency per question (batch-dependent), accuracy = execution accuracy.

**Cost assumptions (parameters of `make_all.py`):** GPU g2-standard-4 (1x L4) on-demand at $0.71/hour; token-priced view at $1.00 per 1M uncached input tokens, $4.00 per 1M output tokens, cached input billed at 10% of the input price. The API prices are illustrative, not a quote for a specific provider; only ratios between configurations carry over.

## 1. Cost model (C6)

Files: `cost/per_run.csv` (all 56 runs), `cost/latency_fit.csv`, `cost/breakeven*.csv`, `cost/breakeven.png`.

Makespan is estimated three ways. **sim**: the run's databases are list-scheduled in subset order on 8 workers, each database taking the sum of its questions' wall time (this is how `run_agent.py` schedules them). **llm**: the same schedule using LLM seconds only (GPU-bound; removes database-side stalls). **log**: the interval between this run's start and the next start in the queue log (includes ~3 min of vLLM start-up plus scoring; an upper bound). $ per 1k = makespan / questions in the run (398) x 1000 x $/hour. All runs process the 98 design questions as well, so cost is per question over all 398.

| Run | EX % | Prompt tok/q | Uncached prompt tok/q | Output tok/q | LLM s/q | $/1k (sim) | $/1k (llm) | $/1k (log) | $/1k API view |
|---|---|---|---|---|---|---|---|---|---|
| v5/v5_baseline | 42.3 | 9313 | 1257 | 584 | 37.9 | 1.503 | 1.500 | 1.598 | 4.40 |
| v5/v5_combo_ngram | 50.0 | 4220 | 564 | 296 | 13.2 | 0.427 | 0.426 | 0.512 | 2.11 |
| v5/v5_schema_combo_ngram | 47.7 | 5485 | 813 | 316 | 14.4 | 0.475 | 0.474 | 0.567 | 2.54 |
| v5/v5_mem_ngram | 51.0 | 4821 | 405 | 200 | 10.1 | 0.319 | 0.318 | 0.409 | 1.65 |
| v5/v5_ugt_ngram | 55.3 | 8324 | 461 | 239 | 11.5 | 0.393 | 0.392 | 0.476 | 2.20 |
| v5/v5_nothink_mem_ngram | 50.0 | 6830 | 828 | 122 | 6.3 | 0.219 | 0.211 | 0.305 | 1.92 |
| v4/v4_baseline | 43.3 | 9426 | 1299 | 580 | 37.8 | 1.450 | 1.448 | 1.545 | 4.43 |
| v4/v4_baseline_ngram | 44.7 | 9111 | 1331 | 553 | 25.8 | 0.945 | 0.935 | 1.070 | 4.32 |
| v4/v4_combo | 49.0 | 4348 | 572 | 294 | 18.9 | 0.654 | 0.653 | 0.743 | 2.12 |
| v4/v4_combo_ngram | 49.0 | 4084 | 538 | 289 | 12.9 | 0.429 | 0.428 | 0.519 | 2.05 |
| v4/v4_best | 51.3 | 3647 | 405 | 189 | 12.2 | 0.372 | 0.371 | 0.465 | 1.48 |
| v4/v4_best_ngram | 49.7 | 3209 | 374 | 185 | 9.3 | 0.290 | 0.289 | 0.380 | 1.40 |
| v4/v4_no_thoughts | 44.3 | 7447 | 1235 | 163 | 15.2 | 1.841 | 0.649 | 1.982 | 2.51 |
| v4/v4_no_thoughts_ngram | 45.0 | 7047 | 1203 | 161 | 13.8 | 10.633 | 0.772 | 10.737 | 2.43 |
| v3/baseline | 43.3 | 9297 | 1268 | 587 | 38.3 | 1.608 | 1.605 | – | 4.42 |
| v3/baseline_nopc | 44.7 | 9696 | 9696 | 598 | 55.1 | 1.863 | 1.854 | – | 12.09 |

- GPU cost per 1,000 questions falls from $1.50 (v5 baseline) to $0.22 for `v5_nothink_mem_ngram` (-85%) and $0.39 for `v5_ugt_ngram` (-74%). The sim and log estimates agree to within the fixed start-up overhead for ordinary runs.

- In the token-priced view the saving is smaller ($4.40 -> $1.92 and $2.20), because n-gram speculative decoding cuts time but not tokens, and an API bills tokens. Speculation is a self-hosting saving only.

- Outliers: `v4_no_thoughts` and `v4_no_thoughts_ngram` have wall-time makespans of 1.03 h and 5.96 h although their LLM time is small (0.43 h GPU-bound): a database query that ignored the timeout and was re-run (fixed in v5; see results.md). Use the 'llm' column for these two.

- Prefix caching (v3 baseline vs baseline_nopc) is the largest single token-priced effect: uncached prompt tokens 9696 -> 1268 per question, API view $12.09 -> $4.42.

### Latency model

Per LLM call: `latency_s = a + b x output_tokens + c x uncached_prompt_tokens` (OLS, all calls of the run).

| Run | Spec. | a (s) | b (ms / output tok) | c (ms / uncached prompt tok) | R² | calls |
|---|---|---|---|---|---|---|
| v5/v5_baseline | none | 0.09 | 63.1 | 0.355 | 0.980 | 2647 |
| v4/v4_baseline | none | 0.12 | 63.0 | 0.335 | 0.981 | 2651 |
| v3/baseline | none | 0.17 | 62.5 | 0.393 | 0.979 | 2700 |
| v3/baseline_nopc | none | 0.26 | 83.1 | 0.375 | 0.744 | 2683 |
| v4/v4_combo | none | 0.13 | 61.9 | 0.371 | 0.983 | 1480 |
| v4/v4_baseline_ngram | ngram | 1.39 | 29.3 | 0.183 | 0.313 | 2598 |
| v5/v5_combo_ngram | ngram | 1.06 | 30.7 | 0.084 | 0.423 | 1509 |
| v5/v5_ugt_ngram | ngram | 0.32 | 42.8 | 0.148 | 0.563 | 1325 |
| v5/v5_nothink_mem_ngram | ngram | 0.21 | 37.4 | 0.963 | 0.543 | 1766 |
| v4/v4_baseline_submit_draft | none | 0.20 | 67.2 | -0.420 | 0.862 | 2620 |
| v4/v4_branch_on_error | none | 3.84 | 13.2 | 2.056 | 0.420 | 2600 |

- Without speculation, decoding dominates: b = 63.1 ms per output token (median over 36 non-evo runs without speculation; R² median 0.981), while an uncached prompt token costs ~0.2-0.4 ms, i.e. one output token costs as much as roughly 150-300 uncached prompt tokens. Reasoning cost is therefore an output-token problem; memory and caching matter mostly through the tokens and steps they remove.

- With n-gram speculation the per-token cost is lower and much less predictable (b ~20-47 ms, R² 0.3-0.8): acceptance depends on how much of the output is copied from the context. Runs whose calls are not plain decodes (submit_draft's prompt-logprob requests, branch_on_error's 4 parallel candidates) also fit poorly; their 'a/c' coefficients are not interpretable.

### Memory construction cost and break-even

Memory is built online from the agent's own tool results, so it costs no extra LLM calls; its cost is the longer prompt it adds and any behaviour change. The break-even curve plots, by question position within a database, the cumulative LLM seconds saved versus the reference (mean over the 11 databases; a database with fewer questions keeps its final total). Break-even = first position after which the cumulative saving stays positive.

![break-even](cost/breakeven.png)

| Memory vs reference | Kind | Break-even question (pooled) | Median DB break-even | DBs never even | Max deficit (s/DB) | Q1 extra LLM s | Total saved (s/DB) | Saved per question (s) |
|---|---|---|---|---|---|---|---|---|
| v3 db_memory (text) | clean | 1 | 6 | 1/11 | 0.0 | -2.6 | 260 | 7.2 |
| v3 db_memory_prefix (KV) | clean | 1 | 2 | 1/11 | 0.0 | -2.7 | 354 | 9.8 |
| v3 db_memory, no evidence | clean | 3 | 2 | 3/11 | 49.8 | +49.8 | 238 | 6.6 |
| evo refresh (changing DB) | clean | 2 | 5 | 0/11 | 0.3 | +0.3 | 410 | 11.3 |
| evo stale (changing DB) | clean | 3 | 19 | 5/11 | 53.3 | +53.3 | 62 | 1.7 |
| evo flush (changing DB) | clean | 2 | 6 | 3/11 | 0.6 | +0.6 | 182 | 5.0 |
| evo invalidate (changing DB) | clean | 1 | 2 | 2/11 | 0.0 | -2.3 | 283 | 7.8 |
| v5 memory vs full-schema prefix | clean | 7 | 8 | 0/11 | 4.2 | +3.4 | 46 | 1.3 |
| v4 combo (whole config) | config | 1 | 1 | 0/11 | 0.0 | -10.8 | 714 | 19.7 |
| v5 mem_ngram (whole config) | config | 1 | 1 | 0/11 | 0.0 | -12.3 | 1042 | 28.8 |
| v5 ugt_ngram (whole config) | config | 1 | 1 | 0/11 | 0.0 | -18.6 | 983 | 27.2 |
| v5 nothink_mem_ngram (whole config) | config | 1 | 1 | 0/11 | 0.0 | -20.1 | 1171 | 32.4 |

- In the clean pairs (memory is the only difference) memory pays for itself by the 1st-3rd question of a database (median database: 2nd-6th). The deficit before that is at most ~50 s per database and comes from trajectory divergence on the very first questions (the memory block is empty or tiny there), not from building the memory.

- Exceptions: `evo_stale` (memory never updated on a changing database) saves almost nothing in total and 5 of 11 databases never break even (62 s saved per database in total vs 410 s for refresh); its cumulative saving peaks around question 30 and then erodes as the stale facts accumulate. Memory vs the full-schema prefix (v5) needs ~7 questions to win, since the schema prefix is itself a strong form of reuse.

- The whole-configuration curves (memory + short/no thoughts + loop stop + speculation vs baseline) are positive from question 1, because most of their saving does not depend on memory.

## 2. Pareto frontier

Files: `pareto/pareto.csv`, `pareto/pareto_llm_s.png`, `pareto/pareto_usd.png`. All 35 v4/v5 runs on the same 300 held-out questions (evolving-database runs, which have no evidence, and the design-only calibration run excluded). Whiskers: 95% intervals of each run's mean from one paired bootstrap (the same resampled questions for every run). $ uses the GPU-bound ('llm') makespan; its whisker scales the LLM-s interval.

![pareto LLM s](pareto/pareto_llm_s.png)

![pareto $](pareto/pareto_usd.png)

| Run | EX % [95% CI] | LLM s/q [95% CI] | $/1k (llm) | Output tok/q | Frontier (s) | Frontier ($) |
|---|---|---|---|---|---|---|
| v5/v5_nothink_mem_ngram | 50.0 [44.3, 55.7] | 6.3 [6.0, 6.6] | 0.211 | 122 | yes | yes |
| v5/v5_mem_ngram | 51.0 [45.3, 56.7] | 10.1 [9.4, 10.8] | 0.318 | 200 | yes | yes |
| v5/v5_ugt_ngram | 55.3 [49.3, 61.0] | 11.5 [10.9, 12.0] | 0.392 | 239 | yes | yes |
| v4/v4_best | 51.3 [45.7, 57.3] | 12.2 [11.2, 13.4] | 0.371 | 189 |  | yes |

- The frontier is three v5 configurations: `v5_nothink_mem_ngram` (cheapest), `v5_mem_ngram`, and `v5_ugt_ngram` (most accurate); on the $ axis `v4_best` also sits on it (its 8-way schedule was slightly shorter). Every baseline, every echo/typed-thought variant and every other v4 configuration is dominated.

- Caveat: the accuracy whiskers of all frontier points overlap each other and most of the dominated cluster at 47-51%. The frontier is a statement about point estimates; along the accuracy axis only `v5_ugt_ngram` separates from the baselines after multiple-comparison correction (Section 5).

## 3. Reasoning elasticity of accuracy

File: `elasticity/elasticity.csv` / `.md`. Δ = treatment − reference on the same 300 questions. Thought tokens are counted with the Qwen2.5-Coder tokenizer on the parsed Thought text. Elasticity = Δaccuracy (points) per 100 output tokens, per 100 Thought tokens, and per step; 95% CI from a paired bootstrap of the ratio, 'unbounded' when the denominator's CI contains 0. Negative elasticity means fewer tokens came with higher accuracy.

| Pair | Δ acc (pts) [95% CI] | Δ output tok/q | Δ Thought tok/q | Δ steps/q | pts per 100 output tok | pts per 100 Thought tok | pts per step |
|---|---|---|---|---|---|---|---|
| short_thoughts vs baseline | -0.3 [-6.0, +5.0] | -166 | -157 | +0.19 | +0.20 [-2.86, +3.88] | +0.21 [-3.00, +3.94] | -1.72 [unbounded] |
| v4_no_thoughts vs v4_baseline | +1.0 [-4.0, +6.0] | -417 | -372 | -0.19 | -0.24 [-1.41, +0.95] | -0.27 [-1.57, +1.06] | -5.17 [unbounded] |
| v4_adaptive_thoughts vs v4_baseline | +6.0 [+0.7, +11.7] | -259 | -227 | +0.09 | -2.31 [-4.49, -0.22] | -2.65 [-5.08, -0.27] | +66.67 [unbounded] |
| v4_no_thoughts_ngram vs v4_baseline_ngram | +0.3 [-4.7, +5.7] | -392 | -360 | -0.10 | -0.09 [-1.41, +1.24] | -0.09 [-1.56, +1.34] | -3.23 [unbounded] |
| v4_combo vs v4_baseline | +5.7 [+0.3, +11.7] | -286 | -238 | -2.91 | -1.98 [-4.00, -0.11] | -2.39 [-4.80, -0.13] | -1.95 [-3.93, -0.11] |
| v4_combo_ngram vs v4_baseline_ngram | +4.3 [-2.0, +10.7] | -264 | -229 | -2.82 | -1.64 [-3.94, +0.75] | -1.89 [-4.61, +0.86] | -1.54 [-3.68, +0.69] |
| v4_combo_adaptive vs v4_combo | -0.3 [-5.0, +4.3] | -46 | -41 | +0.19 | +0.72 [-9.56, +12.04] | +0.81 [-10.22, +13.30] | -1.72 [-40.74, +46.88] |
| v5_nothink_mem_ngram vs v5_mem_ngram | -1.0 [-6.3, +4.3] | -78 | -98 | +1.08 | +1.28 [-5.44, +8.73] | +1.02 [-4.33, +6.40] | -0.92 [-5.84, +3.99] |
| v5_ugt_ngram vs v5_nothink_mem_ngram | +5.3 [+0.0, +11.0] | +117 | +97 | -1.08 | +4.56 [+0.00, +9.64] | +5.50 [+0.00, +11.55] | -4.95 [-10.53, -0.00] |
| v5_ugt_ngram vs v5_mem_ngram | +4.3 [+0.3, +8.7] | +39 | -1 | +0.01 | +11.07 [+0.69, +28.26] | -446.74 [unbounded] | +650.00 [unbounded] |
| v5_typed_ugt_echo_ngram vs v5_ugt_echo_ngram | -3.0 [-9.3, +3.3] | +199 | +40 | +0.35 | -1.51 [-4.60, +2.01] | -7.54 [-23.90, +8.78] | -8.57 [-32.35, +12.50] |
| v5_combo_ngram vs v5_baseline | +7.7 [+2.0, +13.0] | -289 | -237 | -3.00 | -2.65 [-4.52, -0.74] | -3.24 [-5.47, -0.90] | -2.55 [-4.34, -0.70] |


- Removing or shortening free-form thoughts is accuracy-neutral: short_thoughts (-166 output tok/q), no_thoughts (-417), no_thoughts_ngram (-392) all move accuracy by at most ±1 point with CIs about ±5; elasticity CIs straddle 0 (e.g. -0.24 [-1.41, +0.95] points per 100 tokens for no_thoughts). Roughly two thirds of a baseline's output tokens are Thought text that does not buy accuracy.

- The one place where *more* reasoning tokens buy accuracy is targeted: uncertainty-gated thinking vs no thinking (`v5_ugt_ngram` vs `v5_nothink_mem_ngram`) adds ~117 output tokens per question and gains +5.3 points (CI lower bound ~0), about +4.6 points per 100 output tokens. Thinking only when the next action is uncertain is worth far more per token than always thinking.

- Whole-configuration pairs (combo vs baseline) show negative elasticity (-1.6 to -2.7 points per 100 tokens): they cut tokens and gain accuracy at the same time, so the gain comes from memory/stop rules, not from reasoning less. Per-step elasticities are mostly unbounded because step counts barely change for thought-only interventions.

## 4. Characterization (C1)

Files: `characterization/roles.csv`, `repetition.csv`, `cross_agent.csv`, `roles.png`. All 398 questions per run. Roles are heuristic (see the script docstring); 'question interpretation' is the Thought of the first step, written before any observation.

![roles](characterization/roles.png)

| Run | Steps/q | Output tok/q | Thought % | Interp. % | Schema % | Values % | Join % | SQL draft % | Repair % | Submit % |
|---|---|---|---|---|---|---|---|---|---|---|
| v3/baseline | 6.78 | 610 | 64 | 9 | 21 | 1 | 2 | 29 | 22 | 15 |
| v4/v4_baseline | 6.66 | 589 | 64 | 9 | 22 | 2 | 2 | 30 | 21 | 14 |
| v5/v5_baseline | 6.65 | 597 | 64 | 9 | 21 | 2 | 2 | 29 | 21 | 15 |
| v5/v5_combo_ngram | 3.79 | 302 | 46 | 14 | 10 | 2 | 3 | 37 | 9 | 25 |
| v4/v4_best | 3.18 | 186 | 47 | 23 | 7 | 2 | 2 | 45 | 16 | 5 |
| v5/v5_mem_ngram | 3.24 | 197 | 48 | 22 | 10 | 2 | 1 | 43 | 17 | 6 |
| v5/v5_ugt_ngram | 3.33 | 243 | 41 | 17 | 4 | 1 | 2 | 35 | 11 | 30 |
| v5/v5_nothink_mem_ngram | 4.44 | 123 | 0 | 0 | 10 | 1 | 1 | 48 | 7 | 33 |

Shares are of output tokens; step shares and LLM-time shares are in `roles.csv`.

| Run | Identical repeated steps % | Near-identical SQL % | Output tok in repeats % | Questions with a repeat % | Exploration facts derived /q | …already derived by an earlier question on the DB % | Output tok re-deriving % | 8 agents: own earlier % | 8 agents: only another agent earlier % | 8 agents: any other agent earlier % | 8 agents: concurrent only % |
|---|---|---|---|---|---|---|---|---|---|---|---|
| v3/baseline | 19.7 | 5.4 | 30.1 | 36 | 3.08 | 91 | 27.0 | 58 | 14 | 73 | 19 |
| v4/v4_baseline | 19.7 | 4.5 | 28.1 | 34 | 3.16 | 91 | 27.8 | 58 | 14 | 72 | 19 |
| v5/v5_baseline | 19.3 | 5.0 | 28.1 | 34 | 3.06 | 91 | 27.3 | 58 | 15 | 73 | 18 |
| v5/v5_combo_ngram | 3.8 | 7.6 | 14.7 | 23 | 1.11 | 80 | 15.0 | 29 | 33 | 62 | 18 |
| v4/v4_best | 4.1 | 7.7 | 17.7 | 23 | 0.61 | 66 | 9.5 | 15 | 35 | 49 | 16 |
| v5/v5_mem_ngram | 3.7 | 7.1 | 16.7 | 22 | 0.69 | 71 | 11.9 | 16 | 37 | 52 | 18 |
| v5/v5_ugt_ngram | 6.6 | 6.9 | 15.6 | 25 | 0.75 | 68 | 6.6 | 18 | 33 | 47 | 17 |
| v5/v5_nothink_mem_ngram | 5.5 | 3.7 | 13.5 | 21 | 1.88 | 89 | 9.5 | 42 | 31 | 72 | 16 |

- Baseline (v5): 45% of steps and 26% of output tokens explore the schema/values/joins; repair takes 21% of output tokens; 64% of all output tokens are Thought text.

- Within a question, 19% of baseline steps exactly repeat an earlier action and 5% are near-identical SQL; together 28% of output tokens. Loop stop and memory cut exact repeats to ~4-7%.

- Across questions on the same database, 91% of the baseline's exploration fact derivations re-derive a fact an earlier question already found (27% of all output tokens). This is the materialized-view opportunity: the same 'query' (describe table, list values, test a join) is recomputed from scratch. With memory the agent derives 0.6-0.8 facts per question (1.9 without thoughts) instead of ~3.1.

- Cross-agent potential (simulated: 8 agents splitting each database's questions round-robin, in lockstep rounds): for the baseline, 73% of fact derivations were already made by some other agent in an earlier round, but 58% were also already made by the same agent, so a shared memory adds only 15% on top of a private per-agent memory (another 18% are derived concurrently and could only be shared with finer-grained publishing). For runs that already have memory, the residual derivations are more often new to the agent (own 15-42%), so sharing would cover 31-37% of what remains. Cross-agent sharing is a second-order gain once per-database memory exists.

## 5. Statistics

Files: `stats/comparisons.csv` (all 98 accuracy comparisons: each run vs its version baseline and vs its version combo, evo runs vs evo_nomem, and the repeated-order pairs), `stats/equivalence.csv`, `stats/noise_floor.csv`.

- **Multiple comparisons:** 25 of 98 comparisons have exact McNemar p < 0.05 uncorrected; after Holm correction over the whole family, 3 remain:

  - `v5_typed_ugt_echo_ngram` vs `v5_combo_ngram`: -15.7 points, Holm p = 0.0002
  - `v5_ugt_echo_ngram` vs `v5_combo_ngram`: -12.7 points, Holm p = 0.0107
  - `v5_ugt_ngram` vs `v5_baseline`: +13.0 points, Holm p = 0.0016

  The +13.0-point gain of `v5_ugt_ngram` over the v5 baseline is the only positive accuracy claim that survives correction; v5_combo_ngram, v5_mem_ngram, v5_nothink_mem_ngram (+7.7 to +8.7) and all v4 gains do not (raw p 0.005-0.07, Holm p >= 0.44). The two echo variants are significantly *worse* than combo.

- **Database-cluster bootstrap:** resampling the 11 databases instead of questions widens CIs for memory configurations (e.g. v5_ugt_ngram vs baseline: iid 95% CI vs cluster 95% CI below) because memory makes questions within a database dependent.

| Comparison | Δ EX (pts) | iid 95% CI | DB-cluster 95% CI | Flips | McNemar p | Holm p |
|---|---|---|---|---|---|---|
| db_memory_noev vs baseline_noev | +7.3 | [+1.7, +12.7] | [+3.2, +11.6] | +49/-27 | 0.0154 | 1.000 |
| evo_refresh vs evo_nomem | +4.3 | [-0.7, +9.7] | [-0.8, +9.3] | +39/-26 | 0.1360 | 1.000 |
| v4_best vs v4_baseline | +8.0 | [+2.3, +13.7] | [+4.7, +11.8] | +50/-26 | 0.0079 | 0.696 |
| v4_combo vs v4_baseline | +5.7 | [+0.3, +11.7] | [+0.0, +10.3] | +48/-31 | 0.0712 | 1.000 |
| v4_combo_trust vs v4_combo | +4.7 | [+0.0, +9.3] | [+0.0, +10.1] | +32/-18 | 0.0649 | 1.000 |
| v5_combo_ngram vs v5_baseline | +7.7 | [+2.0, +13.0] | [+2.1, +12.5] | +52/-29 | 0.0140 | 1.000 |
| v5_mem_ngram vs v5_baseline | +8.7 | [+3.0, +14.3] | [+4.0, +13.6] | +53/-27 | 0.0049 | 0.438 |
| v5_nothink_mem_ngram vs v5_baseline | +7.7 | [+1.7, +13.7] | [+2.1, +13.7] | +52/-29 | 0.0140 | 1.000 |
| v5_ugt_ngram vs v5_baseline | +13.0 | [+7.3, +19.0] | [+5.4, +21.5] | +60/-21 | 0.0000 | 0.002 |
| v5_ugt_ngram vs v5_combo_ngram | +5.3 | [+0.3, +10.3] | [+0.4, +11.6] | +38/-22 | 0.0519 | 1.000 |

- **Equivalence (TOST, margin ±3 points, α = 0.05):** 'accuracy unchanged' can be *claimed* only if the 90% CI of the paired difference lies inside ±3 points.

| Comparison | Δ EX (pts) | 90% CI (iid) | TOST p | Equivalent (iid) | 90% CI (DB cluster) | Equivalent (cluster) |
|---|---|---|---|---|---|---|
| baseline_nopc vs baseline | +1.3 | [-1.5, +4.1] | 0.163 | no | [-1.2, +4.3] | no |
| baseline_nopc vs combo | -4.3 | [-9.2, +0.5] | 0.674 | no | [-8.5, +0.0] | no |
| combo vs baseline | +5.7 | [+0.9, +10.4] | 0.821 | no | [+3.1, +8.1] | no |
| db_memory vs baseline | +0.0 | [-4.6, +4.6] | 0.141 | no | [-4.4, +4.5] | no |
| db_memory vs combo | -5.7 | [-10.1, -1.2] | 0.838 | no | [-10.7, -0.7] | no |
| db_memory_prefix vs baseline | +5.0 | [+0.1, +9.9] | 0.751 | no | [+1.8, +7.9] | no |
| db_memory_prefix vs combo | -0.7 | [-4.8, +3.5] | 0.179 | no | [-3.1, +1.7] | no |
| loop_stop vs baseline | -0.7 | [-3.4, +2.0] | 0.076 | no | [-2.7, +1.4] | yes |
| loop_stop vs combo | -6.3 | [-11.1, -1.6] | 0.875 | no | [-9.2, -3.2] | no |
| short_thoughts vs baseline | -0.3 | [-4.7, +4.0] | 0.157 | no | [-3.9, +3.4] | no |
| short_thoughts vs combo | -6.0 | [-10.1, -1.9] | 0.884 | no | [-9.2, -2.8] | no |
| evo_refresh vs evo_nomem | +4.3 | [-0.1, +8.7] | 0.691 | no | [+0.0, +8.5] | no |
| v4_baseline_ngram vs v4_baseline | +1.3 | [-1.6, +4.2] | 0.172 | no | [-1.4, +4.0] | no |
| v4_baseline_ngram vs v4_combo | -4.3 | [-9.5, +0.8] | 0.665 | no | [-10.5, +2.0] | no |
| v4_best vs v4_baseline | +8.0 | [+3.3, +12.7] | 0.959 | no | [+5.1, +11.2] | no |
| v4_best vs v4_combo | +2.3 | [-1.8, +6.5] | 0.395 | no | [-2.2, +6.9] | no |
| v4_best_ngram vs v4_baseline | +6.3 | [+1.3, +11.4] | 0.863 | no | [+2.5, +10.1] | no |
| v4_best_ngram vs v4_combo | +0.7 | [-3.4, +4.7] | 0.170 | no | [-4.5, +5.3] | no |
| v4_combo vs v4_baseline | +5.7 | [+0.8, +10.5] | 0.817 | no | [+1.0, +9.9] | no |
| v4_combo_ngram vs v4_baseline | +5.7 | [+0.8, +10.6] | 0.814 | no | [+1.6, +9.8] | no |
| v4_combo_ngram vs v4_combo | +0.0 | [-2.7, +2.7] | 0.033 | yes | [-2.8, +2.5] | yes |
| v4_no_thoughts_ngram vs v4_baseline | +1.7 | [-2.4, +5.7] | 0.295 | no | [-2.4, +6.3] | no |
| v4_no_thoughts_ngram vs v4_combo | -4.0 | [-8.8, +0.8] | 0.635 | no | [-10.1, +2.2] | no |
| v5_combo_ngram vs v5_baseline | +7.7 | [+2.8, +12.5] | 0.942 | no | [+3.1, +11.9] | no |
| v5_mem_ngram vs v5_baseline | +8.7 | [+3.8, +13.5] | 0.973 | no | [+4.7, +12.9] | no |
| v5_mem_ngram vs v5_combo_ngram | +1.0 | [-3.3, +5.3] | 0.221 | no | [-2.0, +3.7] | no |
| v5_nothink_mem_ngram vs v5_baseline | +7.7 | [+2.8, +12.5] | 0.942 | no | [+3.1, +12.7] | no |
| v5_nothink_mem_ngram vs v5_combo_ngram | +0.0 | [-4.8, +4.8] | 0.154 | no | [-3.1, +3.4] | no |
| v5_schema_combo_ngram vs v5_baseline | +5.3 | [+0.6, +10.0] | 0.793 | no | [+1.0, +9.2] | no |
| v5_schema_combo_ngram vs v5_combo_ngram | -2.3 | [-6.9, +2.2] | 0.405 | no | [-5.7, +1.3] | no |
| v5_ugt_ngram vs v5_baseline | +13.0 | [+8.2, +17.8] | 1.000 | no | [+6.6, +20.3] | no |
| v5_ugt_ngram vs v5_combo_ngram | +5.3 | [+1.1, +9.6] | 0.819 | no | [+1.0, +10.5] | no |

- Only 3 comparisons in the whole family establish equivalence within ±3 points: `v4_combo_branch` vs `v4_combo`, `v4_combo_ngram` vs `v4_combo`, `v4_combo_submit_draft` vs `v4_combo`; i.e. n-gram speculation (lossless by design), branch_on_error and submit_draft leave combo's accuracy unchanged. None of the 'no accuracy change' readings for short_thoughts, loop_stop, db_memory, no_thoughts, prefix caching off or the headline configurations vs combo is *demonstrated* at ±3 points (loop_stop vs baseline passes only with the database-cluster CI): with 300 questions and 20-100 discordant pairs the 90% CI is ±3-5 points wide. They should be phrased as 'no detectable change' (with the CI), not 'unchanged'. A ±5-point margin would be met by several (short_thoughts, db_memory, v5_nothink_mem_ngram and v4_best_ngram vs combo).

### Noise floor (repeated question orders)

| Repeat pair | EX a % | EX b % | Δ (pts) | Per-question agreement % | Discordant | McNemar p | LLM s/q a / b |
|---|---|---|---|---|---|---|---|
| v5_baseline vs v5_baseline_o1 | 42.3 | 45.3 | -3.0 | 92 | 25 | 0.108 | 37.9 / 37.2 |
| v5_baseline vs v5_baseline_o2 | 42.3 | 43.0 | -0.7 | 93 | 20 | 0.824 | 37.9 / 37.3 |
| v5_baseline_o1 vs v5_baseline_o2 | 45.3 | 43.0 | +2.3 | 92 | 25 | 0.230 | 37.2 / 37.3 |
| v5_combo_ngram vs v5_combo_ngram_o1 | 50.0 | 50.0 | +0.0 | 81 | 58 | 1.000 | 13.2 / 13.4 |
| v5_ugt_echo_ngram vs v5_ugt_echo_ngram_o1 | 37.3 | 48.7 | -11.3 | 67 | 98 | 0.001 | 11.8 / 12.2 |
| v5_ugt_echo_ngram vs v5_ugt_echo_ngram_o2 | 37.3 | 47.7 | -10.3 | 66 | 101 | 0.003 | 11.8 / 10.6 |
| v5_ugt_echo_ngram_o1 vs v5_ugt_echo_ngram_o2 | 48.7 | 47.7 | +1.0 | 75 | 75 | 0.818 | 12.2 / 10.6 |
| baseline vs baseline_rep | 43.3 | 43.7 | -0.3 | 91 | 27 | 1.000 | 38.3 / 38.6 |

- Baseline orders differ by up to 3.0 points (42.3-45.3%) with 7-8% of questions flipping; combo_ngram is identical in accuracy across two orders but still flips 19% of questions (58 discordant), so aggregate stability hides per-question churn. LLM time is stable to <1 s/q (baseline) and 0.15 s/q (combo).

- The echo variant is order-unstable: order 0 is 10-11 points below orders 1 and 2 (McNemar p < 0.003), so its single-order result is not a property of the mechanism. Treat single-run differences below ~4 points as noise, and note that memory configurations can have larger order effects than the baseline.

## 6. Evolving-database safety (C4)

Files: `evo/exposure.csv`, `evo/stale_exposed_paired.csv`, `evo/maintenance.csv`, `evo/per_question.csv`. No evidence; 96 changes (45 row deletes, 30 column renames, 21 value recodes) applied between questions; answers scored on the database version they were asked on.

Two definitions of a stale fact shown to the agent: **dependency-stale** (affected by an applied change according to the maintenance layer's dependency keys and not refreshed since) and **content-invalid** (re-running the fact's defining query on the replayed database at the question's version gives a different answer than at the version the fact was produced on).

| Run (held-out 300) | EX % | LLM s/q | Facts shown /q | …checked vs replay /q | Dependency-stale shown /q | Content-invalid shown /q | Questions exposed (invalid) % | Wrong /10k | Exposed & wrong /10k | Exposed or wrong /10k |
|---|---|---|---|---|---|---|---|---|---|---|
| v4/evo_nomem | 27.0 | 39.8 | 0.0 | 0.0 | 0.00 | 0.00 | 0 | 7300 | 0 | 7300 |
| v4/evo_stale | 25.3 | 42.5 | 11.2 | 10.6 | 5.40 | 1.63 | 75 | 7467 | 5633 | 9367 |
| v4/evo_flush | 30.0 | 37.0 | 3.4 | 2.2 | 0.00 | 0.00 | 0 | 7000 | 0 | 7000 |
| v4/evo_invalidate | 31.7 | 35.9 | 8.5 | 7.7 | 0.00 | 0.00 | 0 | 6833 | 0 | 6833 |
| v4/evo_refresh | 31.3 | 31.3 | 11.0 | 10.0 | 0.00 | 0.00 | 0 | 6867 | 0 | 6867 |
| v4/evo_refresh_grouped | 31.0 | 36.0 | 11.0 | 10.0 | 0.00 | 0.00 | 0 | 6900 | 0 | 6900 |

- Never-updated memory (`evo_stale`) shows 5.4 dependency-stale facts per question, of which 1.63 are actually invalid; 75% of held-out questions saw at least one invalid fact. Counting a question as unsafe if it was wrong *or* exposed, that is 9367 per 10,000 queries vs 7467 wrong alone.

- All maintained policies (flush, invalidate, refresh, refresh+grouped) show **zero** dependency-stale and zero content-invalid facts. For refresh this is a real check, not a tautology: ~10 facts per question were produced on an earlier database version and re-verified against the replayed database, and none had changed without the dependency tracker catching it.

- Effect of exposure, paired on the 226 held-out questions where `evo_stale` showed invalid facts: evo_stale 25.2% vs evo_refresh 31.9% (McNemar p = 0.017), evo_invalidate 31.9% (p = 0.032), evo_nomem 27.4% (p = 0.55). Stale memory costs ~5-7 points against maintained memory on exactly the exposed questions (uncorrected; the exposed set was chosen from evo_stale's own prompts, not from its outcomes). The unpaired comparison inside evo_stale (exposed 25.2% vs not 25.7%) is confounded by position: exposure only happens later in a database's sequence.

| Run | Policy | Layout | Facts in store | Affected /change | Refreshed /change | Dropped /change | Verified unchanged /change | Maintenance ms /change | Maintenance / LLM time |
|---|---|---|---|---|---|---|---|---|---|
| v4/evo_stale | none | append | 12.7 | 2.77 | 0.00 | 0.00 | 0.00 | 0.42 | 0.0002% |
| v4/evo_flush | flush | append | 7.0 | 1.49 | 0.00 | 6.99 | 0.00 | 0.22 | 0.0001% |
| v4/evo_invalidate | invalidate | append | 10.5 | 1.89 | 0.00 | 1.89 | 0.00 | 0.37 | 0.0003% |
| v4/evo_refresh | refresh | append | 12.2 | 2.54 | 0.30 | 0.22 | 2.02 | 10.35 | 0.0080% |
| v4/evo_refresh_grouped | refresh | grouped | 12.4 | 2.59 | 0.31 | 0.28 | 2.00 | 9.57 | 0.0067% |

- Refresh costs ~10 ms of database time per change (re-running ~2.5 defining queries, of which ~80% return the same answer), i.e. <0.01% of the run's LLM time. Recomputing the view is essentially free compared with letting the agent re-derive the facts: flush keeps fewer facts (7.0 vs 12.3 in store per change) and pays for it in LLM time (37.0 vs 31.3 s per question; Section 1 break-even table).

## Caveats

- **Single runs.** Except the repeated orders (v5_baseline x3, v5_combo_ngram x2, v5_ugt_echo_ngram x3, v3 baseline x2), every condition ran once, including the two headline configurations `v5_ugt_ngram` and `v5_nothink_mem_ngram`. The noise floor shows ~3 points between orders for the baseline and ~11 for an unstable memory variant.

- **Batch-dependent latency.** LLM seconds and every $ figure come from 8 databases sharing one L4; per-call latency depends on what else is in the batch, and the n-gram speedup is larger at batch 1 (1.74x) than at batch 8 (1.41x). Output tokens are the batch-independent cost measure and are reported next to time. Makespan is reconstructed (sim/llm) or bounded (log), not metered.

- **Post-hoc conditions.** combo (v3), v4_best*, v4_no_thoughts_ngram were defined after seeing results; some v4 thresholds were motivated by held-out v3 traces (results.md). Elasticity pairs and break-even pairs were chosen after the runs. Holm correction covers the comparison family listed in `stats/comparisons.csv`, not every comparison one could make.

- **Heuristic labels.** Step roles, near-identical repeats (difflib ≥ 0.9), fact keys and join-condition parsing are regex/heuristic; the cross-agent numbers are a simulation over single-agent trajectories (sharing would change the trajectories themselves).

- **Equivalence.** TOST uses a normal approximation on paired 0/1 differences; the cluster version uses 11 databases, which is a small number of clusters for a percentile bootstrap.

- **Content check.** The replay uses the local DuckDB copies (`../bird_duckdb`), assumed identical to the VM copies; a fact counts as invalid only when its defining query's answer changed between the version it was produced on and the version it was shown on, so facts that were wrong from the start (e.g. the v4 badges.UserId = users.AccountId join) are not counted.

- **API view.** Prices are placeholders; speculation and batching savings do not exist under per-token billing, and API providers' cache discounts and minimum cacheable prefix lengths differ.

