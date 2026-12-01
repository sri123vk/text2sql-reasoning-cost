# Midpoint results (draft)

Status 2026-10-29: data, harness and job scripts are done and tested; **no real
model runs yet** (waiting for a GPU). Every `TBD` below comes from the runs in
`chtc/runs.txt`; nothing in this file is filled from the mock LLM.

## Setup

- BIRD dev (original, md5 `04b4af22…`), 11 databases, converted to DuckDB 2.0.0
  with per-column types from SQLite `typeof()`; all 798 columns (43.6M values)
  verified equal to SQLite.
- Gold-SQL parity SQLite vs DuckDB: 1426/1534 usable (1230 match as written,
  196 after sqlglot transpiling); 108 excluded with reasons in
  `bird_meta/excluded.json` (main causes: `strftime` on text 27, bare columns
  outside GROUP BY 23, ties/case-sensitive LIKE/integer division 22).
  Excluded rate grows with difficulty: simple 4.9%, moderate 8.8%, challenging 15.2%.
- Subset: 398 questions, all 11 databases, BIRD order kept within a database;
  98 design (tuning) / 300 heldout (reported). Difficulty 247 / 117 / 34
  (62 / 29 / 9%, BIRD dev 60 / 30 / 10%).
- Agent: ReAct (list_tables, describe_table, run_sql, submit), max 15 steps.
  Model: Qwen2.5-Coder-7B-Instruct, vLLM v0.31.0, temperature 0, seed 0.
  GPU: TBD (all conditions on the same GPU type).

## Conditions

| Run | Change | Scope |
|---|---|---|
| baseline / baseline_rep | plain ReAct, prefix caching on (run twice: noise floor) | - |
| baseline_nopc | prefix caching off | 1 |
| mask_obs | older observations replaced by a stub (only when shorter) | 1 |
| error_hints | DB errors come back with did-you-mean + columns | 1 |
| db_memory | facts from earlier questions on the same DB, from the agent's own tool results | 2 |
| db_memory_hints | db_memory + error_hints | 1 + 2 |
| schema_upfront | full schema in the prompt (reference) | ref |
| dedup_actions | a repeated identical action returns its earlier result + "change approach" (added after baseline) | 1 |
| db_memory_prefix | db_memory store as a fixed, append-only system-prompt block (4000 chars), so the prefix cache reuses it across questions (added after baseline) | 2 (KV) |
| baseline_noev, db_memory_noev | without BIRD evidence | - |

## RQ1: where does the reasoning cost go? (baseline, heldout)

| Step role | Share of steps | Share of prompt tokens | Share of LLM time |
|---|---|---|---|
| TBD (from `characterize.py`) | | | |

- Re-read context: TBD% of prompt tokens were already in the previous call's prompt.
- Cross-question redundancy: TBD% of exploration steps re-derive a fact an
  earlier question on the same database already found; by position: TBD.
- Role labels hand-checked: TBD / 30 correct.

## RQ2 and RQ3: cost and accuracy vs baseline (heldout, paired bootstrap 95% CI)

**Final v3 (code 8375c48, all 14 conditions, run 2026-10-31 20:21 to 2026-11-01 07:23 UTC, one L4).**
Heldout 300 questions; change vs baseline with 95% CI. Full tables:
`results/v3/compare_heldout.md` and `results/v3/compare_heldout_noev.md`; run log
`results/v3/runall_v3.log`; per-run files in `results/v3/<run>/`.

| Run | EX | Steps | Uncached prompt tok | Completion tok | LLM s / question | Cache-hit share | Flips +/- |
|---|---|---|---|---|---|---|---|
| baseline | 43.3% | 6.7 | 1268 | 587 | 38.3 | 0.864 | - |
| baseline_rep | 43.7% (+0.0 [-3, +4]) | 6.8 (+0.14 [-0.20, +0.46]) | 1340 (+73 [-60, +215]) | 588 (+1 [-36, +35]) | 38.6 (+0.3 [-2.1, +2.5]) | 0.865 | +14/-13 |
| short_thoughts | 43.0% (-0.3 [-5, +5]) | 6.9 (+0.19 [-0.26, +0.65]) | 1265 (-3 [-169, +138]) | 421 (-166 [-214, -122]) | 28.3 (-10.0 [-13.1, -7.2]) | 0.859 | +31/-32 |
| loop_stop | 42.7% (-0.7 [-4, +2]) | 5.8 (-0.84 [-1.18, -0.53]) | 1097 (-171 [-306, -56]) | 493 (-94 [-134, -60]) | 32.0 (-6.4 [-9.0, -4.1]) | 0.824 | +11/-13 |
| db_memory | 43.3% (+0.0 [-6, +6]) | 4.8 (-1.87 [-2.36, -1.40]) | 1042 (-226 [-406, -78]) | 480 (-107 [-166, -45]) | 31.5 (-6.8 [-10.6, -2.7]) | 0.840 | +35/-35 |
| db_memory_prefix | 48.3% (+5.0 [-1, +11]) | 4.4 (-2.23 [-2.73, -1.75]) | 629 (-639 [-817, -478]) | 495 (-93 [-170, -1]) | 31.6 (-6.7 [-11.6, -0.8]) | 0.910 | +47/-32 |
| baseline_nopc | 44.7% (+1.3 [-2, +4]) | 6.9 (+0.17 [-0.13, +0.49]) | 9696 (+8428 [+7179, +9927]) | 599 (+11 [-25, +46]) | 55.1 (+16.8 [+13.7, +20.0]) | 0.000 | +15/-11 |
| dedup_actions | 44.7% (+1.3 [-2, +5]) | 6.4 (-0.32 [-0.63, -0.02]) | 1327 (+60 [-71, +192]) | 548 (-39 [-73, -5]) | 36.1 (-2.2 [-4.4, +0.05]) | 0.851 | +16/-12 |
| mask_obs | 44.3% (+1.0 [-2, +4]) | 6.7 (+0.01 [-0.32, +0.34]) | 1872 (+604 [+392, +824]) | 589 (+2 [-36, +40]) | 39.5 (+1.2 [-1.3, +3.8]) | 0.748 | +14/-11 |
| error_hints | 39.7% (-3.7 [-7, -0.0]) | 6.4 (-0.27 [-0.62, +0.08]) | 1276 (+8 [-126, +132]) | 572 (-15 [-54, +22]) | 37.6 (-0.7 [-3.2, +1.7]) | 0.857 | +8/-19 |
| db_memory_hints | 45.0% (+1.7 [-4, +7]) | 5.0 (-1.72 [-2.22, -1.21]) | 1231 (-37 [-229, +129]) | 500 (-87 [-147, -23]) | 33.4 (-5.0 [-9.0, -0.7]) | 0.845 | +34/-29 |
| schema_upfront (reference) | 49.0% (+5.7 [+0.0, +11]) | 5.2 (-1.48 [-1.90, -1.05]) | 1328 (+60 [-120, +226]) | 468 (-120 [-168, -70]) | 31.2 (-7.1 [-10.3, -3.9]) | 0.831 | +45/-28 |
| **combo** (short_thoughts + loop_stop + db_memory_prefix; post-hoc, run 2026-11-02 on an L4 in us-west1-a) | 49.0% (+5.7 [+0.0, +11]) | 3.7 (-3.02 [-3.44, -2.64]) | 542 (-726 [-906, -569]) | 286 (-301 [-344, -261]) | 18.4 (-20.0 [-22.8, -17.4]) | 0.868 | +47/-30 |

Without BIRD evidence (db_memory_noev vs baseline_noev, heldout 300):

| Run | EX | Steps | Uncached prompt tok | Completion tok | LLM s / question | Flips +/- |
|---|---|---|---|---|---|---|
| baseline_noev | 27.0% | 6.8 | 1215 | 589 | 38.7 | - |
| db_memory_noev | 34.3% (+7.3 [+2, +13]) | 5.0 (-1.86 [-2.32, -1.39]) | 1069 (-146 [-275, -28]) | 496 (-93 [-162, -5]) | 32.7 (-6.0 [-10.5, -0.2]) | +49/-27 |

Noise floor: differences smaller than baseline vs baseline_rep are not claimed
(two decimals in the source table; "-0.0" / "+0.0" CI ends mean the bound rounds to 0).

Reading:
- Prefix (KV) caching saves 16.8 s of 55.1 s per question (-30%) with no accuracy
  change: the largest single saving, confirming the v2 result (-28%) on the fixed harness.
- short_thoughts (-26% LLM time), loop_stop (-17%), db_memory (-18%),
  db_memory_prefix (-17%) and db_memory_hints (-13%) cut cost significantly with no
  detectable accuracy change. dedup_actions (-6%) is not significant.
- KV-level memory (db_memory_prefix) halves computed prompt tokens (-50%) vs text
  memory (-18%); its +5.0 EX is not significant.
- Without BIRD evidence, memory raises EX by +7.3 points (CI excludes 0) and cuts
  time 16%: when the question carries no hints, facts learned from earlier
  questions on the same database substitute for part of them.
- mask_obs does not save time: masking rewrites earlier context, which breaks the
  prefix cache (hit share 0.864 -> 0.748; computed prompt tokens +48%).
- error_hints lowers EX by 3.7 points (+8/-19 flips; CI upper bound ~0, borderline)
  and saves no time.
- schema_upfront is a reference (it gives the full schema, which memory must learn);
  db_memory_prefix reaches similar time (31.6 vs 31.2 s) with fewer steps (4.4 vs 5.2).
- combo (short_thoughts + loop_stop + db_memory_prefix, prefix caching on) cuts LLM time
  from 38.3 to 18.4 s per question (-52%, CI of the difference [-22.8, -17.4] s): the
  savings stack. Output tokens -51%, computed prompt tokens -57%, 3.7 steps instead of 6.7.
  Accuracy 49.0% vs 43.3% (+5.7, CI lower bound rounds to 0: borderline, not claimed).
  Against the run without prefix caching (55.1 s) that is 18.4 s, about -67%; this pairs two
  separate comparisons with baseline, so no CI is given for it.
  combo was added after seeing the v3 results (see protocol changes) and ran on a
  different L4 VM (same machine type, image and code), so it is a follow-up, not a
  pre-registered condition.

## Changes to the protocol so far

- mask_obs never masks an observation shorter than its stub (approved 2026-10-29,
  before any real runs): 54% of design-split observations are under 200 chars,
  shorter than the stub.
- The action parser also accepts the argument on the Action line
  (`Action: run_sql "SELECT ..."`), stripping one pair of wrapping double quotes
  (approved 2026-10-31, after the 30-question pilot, before any reported run).
  Pilot (design split, old parser): EX 3/30; 160 of 338 steps were format errors,
  140 of them this pattern, and 17/30 questions hit the step limit. Replaying the
  new parser on the pilot outputs: all 178 previously parsed steps parse
  identically; 142 of the 160 format errors now parse.
- Second parser fix (approved 2026-10-31, after a second 30-question pilot,
  before any reported run). Pilot v2 (first fix applied): EX 10/30, format errors
  4.3% of steps, 7/30 at the step limit, 5 of those 7 from three shapes: SQL only in
  a code block above a bare `Action: submit`; `"""`-quoted SQL; a
  `Final SQL Query:` label before the SQL. The parser now strips such a label and
  triple quotes, and for run_sql/submit with no argument takes the last code block
  of the reply. Replay: all previously parsed steps with non-empty, unlabelled
  arguments are unchanged (173 in pilot 1, 187 in pilot 2).
- Two conditions added on 2026-10-31 after seeing the baseline runs (all 398
  questions), before any mechanism run: dedup_actions (baseline had 432 repeated
  identical tool calls in 81/398 questions) and db_memory_prefix (text memory vs
  KV-level reuse across questions). Both were checked only with the mock LLM on
  the design split; they are reported on heldout like the others.
- v3 (2026-10-31, after the first 7 full runs; all conditions rerun, results
  before v3 are superseded):
  - Third parser fix: `Action Input: "SELECT ..."` kept its quotes and DuckDB read
    the query as one quoted identifier. Heldout questions affected: 5-7 per run,
    52 in db_memory (47 of them hit the step limit), 47 in db_memory_hints. Replay on
    all saved runs: only steps whose argument was wrapped in quotes change.
  - Memory: a "does not exist" fact is stored only if no table in the database has
    that name (44 of 75 old failure facts were false); a schema too wide for the
    remaining budget is truncated instead of skipped; names needing quotes are quoted.
  - New conditions, designed on the design split: loop_stop (stop after 4 errors
    in a row or the 3rd identical action, fall back to the last query that ran;
    thresholds from replaying baseline/baseline_rep on design: 15-21% of completion
    tokens, at most 2 correct answers at risk) and short_thoughts (one-sentence
    Thought instruction; decoding is ~95% of LLM time, thoughts ~73% of output).
  - Found by an independent review of the runs (parser bug, false failure facts).
  - Decoding: runs before v3 silently used Qwen's generation_config.json
    (repetition_penalty 1.1; temperature 0 overrode its 0.7), so decoding was not
    plain greedy. v3 starts vLLM with `--generation-config vllm` (plain greedy at
    temperature 0, as the protocol states); env.txt records it per run.
    (Decided 2026-10-31; the user left the choice to us.)
  - Second independent review (code + runs + scoring), fixed before any v3 run:
    - Parser: a reply with no Action line but a `Final SQL Query:` / `Submit:` label
      and a query is a submit; an argument that is not a query ("the SQL query
      provided above", empty, None) is replaced by the reply's last SQL code block;
      a second Action line ends the argument; `\"` in SQL becomes `"`. Replay with
      execution on all saved runs (design and heldout): no step that ran before
      fails; 54-559 failing steps per run now run; the only other changes are
      describe_table names losing their quotes.
    - Empty or `None` query gets an actionable error instead of DuckDB's
      'No open result set'.
    - describe_table shortens or drops example values so every column name fits
      the 4000-char observation cap (cards lost 5 columns incl. the join key uuid,
      Match lost 32).
    - An LLM/server failure is no longer recorded as a wrong answer: the question
      is retried on resume; a run aborts after 5 failures in a row (db_memory runs
      abort on the first, to keep question order). Old: db_memory_hints had 6.
    - Without evidence, the evidence text is removed from the tasks, so db_memory
      retrieval cannot use it (db_memory_noev used it before).
    - Agent SQL cannot read files (`enable_external_access=false`, settings locked).
    - Memory notes quote reserved words (`order`, `cross`); dedup/loop_stop keys
      keep letter case; a submit preview's header is no longer stored as a value.
    - Resume refuses a run directory made with other code or settings; the code
      revision is recorded (REVISION file in the tarball).
    - Scoring: a prediction that misses the stored gold key is also compared with
      gold executed on DuckDB at 6 significant digits, only when that gold run
      reproduces the stored key exactly (DuckDB REAL is 32-bit). `correct_strict`
      keeps the old verdict. Re-scored old runs: strict verdicts unchanged; 4-9
      answers per run become correct (all float cases, e.g. q117, q800).
- `combo` condition added on 2026-11-01, AFTER seeing all v3 heldout results
  (so it is a post-hoc, confirmatory-style follow-up, reported as such):
  short_thoughts + loop_stop + db_memory_prefix, i.e. the mechanisms with a
  significant LLM-time saving, with prefix caching on as in every run. Same code
  as v3 (8375c48), compared against the v3 baseline. Mock-LLM smoke test only
  (20 design questions: all submitted, memory block present from question 2).
- GPU VM only (no effect on outputs at temperature 0):
  VLLM_USE_FLASHINFER_SAMPLER=0, because the FlashInfer sampler needs nvcc.

---

## v4 (2026-11-29/30): reasoning-side mechanisms, speculative decoding, evolving databases

Same VM type (one L4, vLLM 0.31.0), same 398 questions, code `ae08d6a` (post-hoc `v4_best*`,
`v4_no_thoughts_ngram`: same code, added 2026-11-30 after seeing the v4 results). Full tables:
`results/v4/compare_vs_baseline.md`, `compare_vs_combo.md`, `compare_evolving.md`. Heldout 300,
paired bootstrap 95% CI; LLM s = sum of per-call latency per question with 8 databases in parallel.

| Condition | EX | LLM s/q | vs baseline |
|---|---|---|---|
| v4_baseline | 43.3% | 37.8 | – |
| v4_combo (short_thoughts+loop_stop+db_memory_prefix) | 49.0% | 18.9 | −50% |
| v4_baseline_ngram (vLLM n-gram speculative decoding) | 44.7% | 25.8 | −32% |
| v4_combo_ngram | 49.0% | 12.9 | −66% |
| v4_adaptive_thoughts | 49.3% (+6.0 [+1,+11]) | 22.0 | −42% |
| v4_no_thoughts | 44.3% | 15.2* | −60% |
| v4_no_thoughts_ngram | 45.0% | 13.8 | −64% |
| v4_combo_gate (combo+submit_gate) | 50.0% | 14.6 | −61% |
| v4_combo_trust (combo+trust_memory) | 53.7% | 16.5 | −56% |
| v4_combo_think_sql | 50.7% | 16.4 | −57% |
| v4_best (combo+gate+trust+think_sql, post-hoc) | 51.3% | 12.2 | −68% |
| v4_best_ngram (post-hoc) | 49.7% | 9.3 | −75% |
| submit_draft, branch_on_error, plan_cache, loop_stop_strict | no gain | | |
| v4_all_ngram | crashed: vLLM died (prompt_logprobs with speculative decoding) | | |

*inflated by one runaway query (see the review below); about 12.5 s without it.

Evolving databases (no evidence, 96 changes, answers scored when given; vs `evo_nomem` 27.0%, 39.8 s):
stale memory (never updated) 25.3%, 42.5 s (+2.8 s, no saving); flush 30.0%, 37.0 s;
invalidate 31.7%, 35.9 s; **refresh 31.3%, 31.3 s (−8.5 s [−12.2, −5.0], −2.3 steps)**;
refresh with grouped layout 31.0%, 36.0 s. Accuracy differences are within noise; the time
saving of incremental refresh is significant, and memory that is not maintained saves nothing.

### Review of v4 (independent analysis of the v4 data, 2026-11-30)
- LLM time is ~62 ms x output tokens (R^2 0.98): report tokens next to time. N-gram speedup depends
  on batch: 1.74x with one database active, 1.41x at 8; the -32% is an 8-way-batch number.
- branch_on_error counts the slowest of 4 candidates as the step time but generates +33% tokens;
  submit_draft re-prefills the whole prompt (vLLM does not read the prefix cache for prompt-logprob
  requests), slowing every other request ~16%. Both are dropped.
- v4_no_thoughts: q710 re-ran a timing-out query 15 times (DuckDB interrupt ignored, 3,197 s DB
  time) and starved the VM's CPUs. Fixed in v5 (a query that timed out is not re-run).
- Memory bug: `join badges.UserId = users.AccountId` (returns rows, but wrong) sat in the
  codebase_community prefix for 35/38 heldout questions in combo/gate/ngram; all 7 predictions
  using it were wrong. trust_memory's +4.7 EX is mostly this database (its trajectories never
  stored the fact), i.e. path dependence, not the instruction. Fixed in v5 (key-join check).
- think_before_sql: 0% compliance (thoughts were not dropped); its gain is a prompt side effect.
- ~29 accuracy tests: ~1.5 false positives expected at alpha 0.05; no accuracy gain over combo is
  significant by McNemar; noise is clustered by database (memory), so iid CIs are optimistic.
- Some thresholds (loop_stop_strict, submit_mechs design) were motivated by heldout v3 traces:
  disclosed here; v5 calibrates UGT on the design split only.

## v5 (2026-11-30/12-01): fixes from the review, uncertainty-gated thinking, repeats

Code `51e2202`. Harness changes from v4: a query that already timed out is not re-run;
`facts_injected` logged. New: `db_memory_v5` (key-join check, example values in schema facts,
column-location facts from binder errors, optional echo of earlier turns), `ugt` (think only when
a 1-token next-action probe is uncertain), `typed_thoughts`. UGT thresholds calibrated on the 98
design questions only (`results/v5/v5_ugt_probe/taus.json`: run_sql and describe 0.85 at 96-97%
agreement; list_tables and submit never gated). Tables: `results/v5/compare_vs_baseline.md`,
`compare_vs_combo_ngram.md`.

| Condition | EX | LLM s/q | vs v5_baseline |
|---|---|---|---|
| v5_baseline (3 orders: 42.3 / 45.3 / 43.0%) | 42.3% | 37.9 | – |
| v5_combo_ngram (2 orders: 50.0 / 50.0%) | 50.0% (+7.7 [+2,+13]) | 13.2 | −65% |
| v5_schema_combo_ngram (fair reference: full schema cached) | 47.7% | 14.4 | −62% |
| v5_mem_ngram (fixed memory + trust + gate) | 51.0% (+8.7 [+3,+14]) | 10.1 | −73% |
| **v5_ugt_ngram** (fixed memory + trust + UGT) | **55.3% (+13.0 [+7,+19])** | 11.5 | −70% |
| **v5_nothink_mem_ngram** (no thoughts + fixed memory + trust) | **50.0% (+7.7 [+2,+13])** | **6.3** | **−83%** |
| v5_ugt_echo_ngram (3 orders: 37.3 / 48.7 / 47.7%) | 37.3% | 11.8 | −69% |
| v5_ugt_echo (no speculation) | 38.7% | 26.2 | −31% |
| v5_typed_ugt_echo_ngram | 34.3% (−8.0) | 16.2 | −57% |

Reading:
- The thinking-free agent with verified memory is the cheapest configuration (6.3 s, −83%) and is
  as accurate as the combo; uncertainty-gated thinking is the most accurate (55.3%). Both beat the
  fair cached-schema reference on time and accuracy.
- Echoing earlier turns into the prompt hurts accuracy and is unstable across orders
  (37-49%): the model anchors on earlier answers. Typed thoughts hurt accuracy. Both negative.
- Repeats: baseline 42.3-45.3% across three orders (noise ~3 points); combo_ngram identical
  across two orders (50.0%, 13.2/13.4 s). Single-run accuracy differences below ~4 points
  should not be claimed; the time savings are far outside the noise.
- v5_ugt_ngram and v5_nothink_mem_ngram ran once each (one order): repeat before final claims.
