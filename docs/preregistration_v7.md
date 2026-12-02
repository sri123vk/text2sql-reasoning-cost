# Pre-registration: v7 Confirmation of Thinking-Time Reduction and Uncertainty-Gated Thinking on Unused BIRD Questions

*Written 2026-12-01, before any v7 run was launched and before any model output on the fresh set existed.
Commit this file, `bird_meta/fresh_v7.json` and `chtc/runs_v7_fresh.txt` together, before launching. The
commit timestamp is the pre-registration time. Changes after launch go into §9 (amendments) with a date and
reason, and they never replace the original text.*

Agenda item: EV1 in `docs/research/master_agenda.md` ("Pre-registered confirmation on fresh questions"),
with the decision rules of `docs/research/audit_and_roadmap.md` §5.1 adapted to the fresh set.

---

## 1. Why this run exists

Every v3–v6 accuracy number comes from the same 300 held-out questions (`bird_meta/subset.json`, split
`heldout`). The design of v4 and v5 mechanisms was informed by v3/v4 held-out results, so those questions
were reused adaptively. The headline accuracy result (`v5_ugt_ngram` +13.0 points over `v5_baseline`,
Holm p = 0.0016 over 98 tests) is one run in one question order. Against the matched memory configuration
(`v5_mem_ngram`) the gating increment is only +4.3 [+0.3, +8.7], and about a third of the gain comes
from card_games. The cost results (output tokens −79%, LLM s −83%) are far outside the noise, but they
were also measured on the reused set only.

v7 runs the frozen configurations on 400 questions that no earlier run has seen, in 3 question orders.
Nothing is tuned on them.

## 2. Data (frozen)

- **Fresh set:** `bird_meta/fresh_v7.json` (md5 `a83b13196d382e304cf5b7cfb091d703`), 400 questions, all
  `split = "heldout"`. Built with
  `python scripts/make_subset.py --tasks <bird_duckdb>/tasks.json --parity bird_meta/parity.json --exclude bird_meta/subset.json --n 400 --seed 7 --design-frac 0 --out bird_meta/fresh_v7.json`.
  - Pool: the 1,426 BIRD dev questions whose gold SQL passes the SQLite/DuckDB parity check
    (`bird_meta/parity.json`, md5 `800cf6c1…`), minus the 398 in `subset.json`, i.e. 1,028 questions.
  - Sampling: the same fraction from every (database, difficulty) cell, the same rule that built `subset.json`.
    Overlap with `subset.json`: 0.
  - `gold_sql_target` comes from parity.json (345 `match_raw`, 55 `match_transpiled`).
  - The same code reproduces `subset.json` byte for byte with the original arguments (md5 `f67b6d79…`).

| Database | simple | moderate | challenging | total (original subset total) |
|---|---|---|---|---|
| california_schools | 14 | 7 | 2 | 23 (23) |
| card_games | 32 | 14 | 4 | 50 (49) |
| codebase_community | 41 | 8 | 1 | 50 (50) |
| debit_card_specializing | 11 | 5 | 1 | 17 (16) |
| european_football_2 | 17 | 12 | 4 | 33 (33) |
| financial | 18 | 10 | 2 | 30 (29) |
| formula_1 | 31 | 11 | 2 | 44 (45) |
| student_club | 26 | 12 | 2 | 40 (41) |
| superhero | 23 | 9 | 4 | 36 (36) |
| thrombosis_prediction | 12 | 19 | 5 | 36 (37) |
| toxicology | 21 | 11 | 9 | 41 (39) |
| **total** | **246** | **118** | **36** | **400 (398)** |

- **Evidence and gold.** BIRD evidence is given to the agent (`--use-evidence`), as in v3–v6. Gold SQL and
  gold results are used only by `scripts/score.py` after the run. No mechanism reads them.
- **No design split.** All 400 questions are evaluation questions. No threshold, prompt, memory budget or
  policy is fitted or changed on them, before or after the run.

## 3. Frozen configurations

Model Qwen/Qwen2.5-Coder-7B-Instruct, vLLM with prefix caching on, greedy decoding (temperature 0, seed 0),
`--generation-config vllm`, max 15 steps, 768 max tokens per call, 8 workers, `--db-threads 2`, DuckDB 2.0.0.
`chtc/run_job.sh` and `scripts/run_all.sh` run exactly as in v6. Each line of `chtc/runs_v7_fresh.txt`
(md5 `84c21def209c2e637261dd13dc9ff818`) adds `--tasks bird/fresh_v7.json --order-seed K`, and the later
`--tasks` overrides `run_job.sh`'s default. Scoring uses `bird/parity.json` (it covers every fresh question).

| Config | `--mechanisms` | spec | extra args |
|---|---|---|---|
| baseline | `none` | none | – |
| baseline_ngram | `none` | ngram | – |
| combo_ngram | `short_thoughts+loop_stop+db_memory_prefix` | ngram | – |
| mem_ngram | `short_thoughts+loop_stop+db_memory_v5+trust_memory+submit_gate` | ngram | – |
| ugt_ngram | `short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt` | ngram | `--ugt-taus-file runs_v5/v5_ugt_probe/taus.json` |
| nothink_mem_ngram | `no_thoughts+loop_stop+db_memory_v5+trust_memory` | ngram | – |

- **n-gram preset** (run_job.sh): `{"method": "ngram", "num_speculative_tokens": 5, "prompt_lookup_max": 5, "prompt_lookup_min": 2}`.
- **UGT thresholds:** `runs_v5/v5_ugt_probe/taus.json` (md5 `8b8771c710d6bc894c45a341a740122b`; in the repo as
  `results/v5/v5_ugt_probe/taus.json`). They were calibrated on the v5 design split: tau_run 0.85,
  tau_explore 0.85, tau_submit 1.01 (submit never gated). The VM must hold this exact file at that path.
- **Memory:** default budgets (`--memory-prefix-budget-chars 4000`, `--memory-budget-chars 1500`), online
  mode, kinds `tables,schema,values,join,failure`, no echo.
- **Learned-stop model:** `results/analysis/learned_stop/model.json` (md5 `910c8b4168da177b0ef6f33333308b0f`)
  is the default `--learned-stop-model`. No v7 configuration enables `learned_stop`, so it is recorded only
  for completeness and must not be changed.
- **Question orders:** each configuration runs with `--order-seed 0`, `1` and `2`. These are seeded
  per-database shuffles. **Note:** v5's "o0" runs used BIRD order (no seed). In v7 all three orders are
  shuffles, so the run-to-run order effect is sampled the same way for every configuration.
- **Code revision:** the commit that contains this file. It is recorded in each run's `env.txt` (`code …`).
  If the packed code differs from it in `rr/` or `scripts/run_agent.py`, note it in §9 before analysis.
- **Run order:** all 6 configurations at order 0, then order 1, then order 2. A partial session can then
  still be analysed at fewer orders (see §7).

## 4. Hypotheses

Reference values (v5, old held-out set, 300 questions; for context only, not used in any test): baseline
42.3% (3-order mean 43.6%), 584 output tokens/q, 37.9 LLM s/q; combo_ngram 50.0%, 296 tok, 13.2 s;
mem_ngram 51.0%, 200 tok, 10.1 s; ugt_ngram 55.3%, 239 tok, 11.5 s; nothink_mem_ngram 50.0%, 122 tok, 6.3 s.

### 4.1 Primary family (Holm within these five tests, α = 0.05)

| ID | Hypothesis | Comparison (order-pooled) | Test (one-sided unless stated) |
|---|---|---|---|
| **H1-cost** | A thinking-free agent with verified memory saves ≥ 70% of baseline LLM time **and** of baseline output tokens. | nothink_mem_ngram vs baseline | For each metric m (LLM s/q, output tokens/q), H0: mean(m_nothink) ≥ 0.30 · mean(m_base). Paired test on d_i = m_nothink,i − 0.30 · m_base,i, using a one-sided paired bootstrap p (see §5). Intersection–union: p = max of the two p values. |
| **H1-acc** | The same agent loses no detectable accuracy: non-inferior to baseline at a 3-point margin. | nothink_mem_ngram vs baseline, EX | H0: Δ ≤ −3 points. One-sided paired bootstrap p for Δ > −3. |
| **H2** | The UGT configuration is more accurate than baseline. | ugt_ngram vs baseline, EX | H0: Δ ≤ 0. One-sided paired sign-flip permutation p. |
| **H3** | Uncertainty gating adds accuracy over the same verified memory without gating. | ugt_ngram vs mem_ngram, EX | H0: Δ ≤ 0. One-sided paired sign-flip permutation p. |
| **H-equiv** | The no-thought agent is equivalent in accuracy to the combo. | nothink_mem_ngram vs combo_ngram, EX | TOST at ±5 points: p = max of the two one-sided bootstrap p values. |

H1 as a whole ("thinking-free + verified memory reaches no detectable accuracy loss with ≥ 70% LLM time
saving") is confirmed only if both H1-cost and H1-acc are rejected after Holm.

### 4.2 Secondary, pre-registered (reported with CIs; no Holm, not used for headline claims)

| ID | Hypothesis | Comparison |
|---|---|---|
| H4 (stack additivity) | Mechanism effects on cost add up on the log scale. The fresh-set log-ratio of LLM s and of output tokens for the steps baseline→baseline_ngram (decoder), baseline_ngram→combo_ngram (short thoughts + loop stop + memory), combo_ngram→mem_ngram (verified memory + trust + submit gate) and mem_ngram→nothink_mem_ngram (thought removal) each lies inside the 95% CI of the same step measured on the old held-out set (v4/v5/v6 runs; v6 for the order-pooled values when ingested). The sum of the four step log-ratios is compared with the directly measured baseline→nothink log-ratio; they telescope by construction, so the test of additivity is that each step's fresh-set value transfers. Where v6 single/pair ablations exist, the interaction contrast (pair effect − sum of singles) is reported on the old set; on the fresh set only the step transfers are testable with these 6 configurations. | per step, ratio CIs |
| H5 | The engine-matched saving: nothink_mem_ngram saves ≥ 70% of baseline_ngram's LLM time (audit: −76% on v4) and ≥ 70% of its output tokens. | nothink_mem_ngram vs baseline_ngram |
| H6 | Verified memory improves on unverified memory at the same thought budget. | mem_ngram vs combo_ngram, EX and tokens |
| H7 | H-equiv at the tighter ±3 margin (expected to fail at n = 400; reported regardless). | nothink_mem_ngram vs combo_ngram |
| H8 | The UGT gain is not concentrated in one database: the ugt − baseline gain with card_games removed has a 95% CI > 0. Also report each database's share of the gain. | ugt_ngram vs baseline |
| H9 | n-gram speculative decoding does not change accuracy beyond batching noise: baseline_ngram vs baseline Δ EX within ±3 (TOST). | baseline_ngram vs baseline |

Everything else (per-difficulty splits, steps, memory statistics, failure taxonomy, prefix-cache hit
share, break-even position) is **exploratory** and is labelled that way.

## 5. Metrics and statistics

- **EX** (primary accuracy): `scripts/score.py` with `bird/parity.json`. The set-equality result key comes from
  the SQLite reference, with the existing 6-significant-digit float tolerance. A question with a harness
  error or no submission counts as wrong.
- **Output tokens/q** (primary cost unit, engine-independent): sum of `completion_tokens` over steps.
- **LLM s/q**: sum of per-call latency at 8-way batching (not wall clock). Also reported: uncached prompt
  tokens/q, steps/q, DB s/q.
- **Order pooling (default):** for each configuration and question, average correctness (0, ⅓, ⅔, 1) and
  cost over the 3 orders. Each comparison uses the 400 per-question differences of these means. Each order
  is also reported separately, with mean and range across orders.
- **Paired bootstrap:** 10,000 resamples of questions, seed 0, percentile 95% CI. One-sided p = share of
  resamples on the H0 side of the margin, with a floor of 1/10,000.
- **Paired sign-flip permutation** (H2, H3): 100,000 random sign flips of the per-question pooled
  differences, seed 0, one-sided.
- **Database-cluster bootstrap:** resample the 11 databases with replacement (10,000 resamples, seed 0).
  It is reported for every primary and secondary comparison and enters the decision rules for H2/H3.
- **McNemar:** exact two-sided McNemar per order on the matched-order pairs (e.g. ugt_o1 vs baseline_o1), for
  H1-acc, H2, H3 and H-equiv. Holm is applied across the McNemar p values of the primary family only
  (4 accuracy comparisons × 3 orders = 12 tests). These are a per-order consistency check; the pooled test
  in §4.1 is the confirmatory one.
- **TOST:** ±3 and ±5 points for every accuracy comparison in §4, using 90% paired-bootstrap CIs
  (equivalent if the 90% CI lies inside the margin).
- **Holm:** only over the five primary p values in §4.1, α = 0.05. No other correction family is used.
  Earlier "Holm over 98" numbers are not mixed with these.
- **Corrected-gold sensitivity:** every v7 run is also re-scored with
  `scripts/rescore_corrected_gold.py --subset bird_meta/fresh_v7.json --runs runs_v7/*` against
  `birdsql/bird_sql_dev_20251106`, on fresh questions whose question and evidence text are unchanged.
  Each primary Δ is reported under both golds.

## 6. Decision rules (fixed now)

| Hypothesis | Confirmed | Not confirmed (inconclusive) | Refuted |
|---|---|---|---|
| H1-cost | Holm-adjusted p < 0.05 (both savings > 70%) | point savings ≥ 70% but adjusted p ≥ 0.05 | either point saving < 70% with its 95% CI upper bound < 70% |
| H1-acc | Holm-adjusted p < 0.05 (Δ > −3) | otherwise, unless refuted | 95% paired CI upper bound < 0 (a detectable loss) |
| H1 overall | H1-cost and H1-acc both confirmed | – | either refuted |
| H2 | **Strong:** Holm p < 0.05, pooled Δ ≥ +6, cluster CI > 0, and every order's Δ > 0. **Medium:** Holm p < 0.05 but Δ < +6 or the cluster CI touches 0. | Holm p ≥ 0.05 and Δ > 0 | Δ ≤ 0, or the 95% paired CI upper bound < +4 |
| H3 | Holm p < 0.05 and cluster CI > 0 | Holm p ≥ 0.05 and Δ > 0 | Δ ≤ 0, or the 95% paired CI upper bound < +2 |
| H-equiv | Holm-adjusted TOST p < 0.05 (equivalent at ±5) | otherwise | 95% paired CI wholly outside ±5 |

**What we will then claim:**
- H1 confirmed: "On unseen questions, a thinking-free agent with verified memory cuts LLM time by X%
  [CI] and output tokens by Y% [CI], and is non-inferior to the baseline at a 3-point margin."
- H2 strong: the audit's §5.1 strong wording ("both cheaper and more accurate, confirmed on unseen
  questions").
- H2 medium: "most accurate point on the frontier, +X [CI], not distinguishable from the other memory
  configurations" (unless H3 is confirmed).
- H2 not confirmed or refuted: drop the accuracy claim. UGT becomes a cost/accuracy operating point, and
  the v5 +13.0 is reported as specific to the reused held-out set and one order.
- H3 not confirmed: UGT's accuracy is attributed to the memory configuration, not to gating.
- H-equiv fails: lead with mem_ngram as the frontier point (audit §5.1).

## 7. What will be reported regardless of outcome

- All 18 runs (or every completed run, if the session is cut short), with per-order and order-pooled EX,
  output tokens/q, LLM s/q, uncached prompt tokens/q and steps/q.
- For every comparison in §4: the point estimate, the paired and cluster CIs, the raw and Holm-adjusted p,
  per-order McNemar, TOST at ±3 and ±5, and which decision-rule cell it landed in.
- Per-database Δ for H2 and H3, including the card_games share.
- The old-set (v5/v6) values next to the fresh values for every configuration, with the shift.
- Both golds (original, corrected) for each primary Δ.
- Harness failures: errors.jsonl counts, retried questions, and any run that had to be re-launched.
- If fewer than 3 orders complete, the primary tests use the orders that completed for **every**
  configuration (the same orders for each), and the report says how many were used. No order is dropped
  for any other reason.
- Exclusions: none planned. A run is re-launched (not dropped) only if more than 2% of its questions hit
  harness errors such as vLLM crashes. The re-launch and its reason go into §9.

## 8. Analysis plan and code

The statistics in §5 are not yet in one script. Before opening any v7 output, implement them (agenda X3:
order-pooled estimates, paired and cluster bootstrap, sign-flip test, TOST, Holm over the primary family).
Freeze that code with a dry run on v5 data, then run it once on v7. The first look at v7 accuracy is the
output of that frozen script. `scripts/compare_runs.py` may be used for monitoring cost and completion
during the session. It also prints EX, so do not read accuracy until the analysis code is frozen.

## 9. Amendments

*(none yet; add dated entries here, never edit the sections above)*
