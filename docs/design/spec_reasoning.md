# Speculative Reuse of Verified Exploration Steps Across Questions on One Database

Mechanism: `spec_reasoning` (variant `spec_reasoning_rel`). Code: `rr/spec_reasoning.py`.
Tests: `tests/test_spec_reasoning.py`. Offline estimate:
`scripts/analysis/spec_reasoning_offline.py` → `results/analysis/spec_reasoning/`.
Run list: `chtc/runs_v8_specreason.txt`. Status: implemented and tested with the mock LLM; the
estimate below comes from saved GPU trajectories. Nothing has been run on a GPU yet.

## 1. Motivation

- Decode dominates LLM time: about 63 ms per output token. An uncached prompt token costs
  about 0.35 ms, so one output token costs as much as roughly 180 prefill tokens
  (`results/analysis/REPORT.md` §1; `docs/research/serving.md` §0).
- In the v5 baseline, exploration steps take 37% of all output tokens:
  - list_tables, describe_table and value probes;
  - 3.25 steps per question and 218 tokens per question.
- Questions on the same database repeat these steps.
- Exploration actions are cheap to check against the database. Their results are
  deterministic and cost milliseconds. Checking a step instead of having the model *decide*
  on it removes its decode cost.

Earlier tries at this kind of reuse failed in two ways. The design is built to avoid both:

| Failure | What happened | Consequence for this design |
|---|---|---|
| `plan_cache` (v4) | Showing the final SQL of a similar earlier question misled the agent (no gain). | Never store or inject SQL that carries answer structure or literals. Only exploration actions, abstracted to identifiers, are stored. |
| `echo` (v5, `docs/failure_taxonomy.md` §3.3) | The model copied the *format* of echoed turns (compressed, multi-action). Multi-action replies went from 0% to 47% of steps, and there were 101 no-answer questions. | Each injected turn is exactly one normal agent turn: `Thought:` / `Action:` / `Action Input:`, then a normal `Observation:` user message. There are no summaries and no multi-action blocks. A test checks that each injected turn parses back to exactly one action. |
| Poisoned join facts (v3/v4) | An unverified join (`badges.UserId = users.AccountId`) was reused on 35 questions. | Joins are injected only if they pass memory_v5's key-join check (`DBMemoryV5._key_join`, reused as is). |
| Speculating tool calls (v4 notes) | Tools take about 0.1% of time, so pre-running tools is worthless. | This mechanism speculates the *reasoning* (decode) that picks the tool call, not the call itself. |

## 2. Mechanism

**Plans.** Plans are written at `task_end`. A plan is written only for a question that ended
in a submit that returned rows, and only from the agent's own trajectory, never from gold.

- Each successful exploration step is abstracted to one of these:

  | Abstract step | Source step |
  |---|---|
  | `("list_tables", "")` | list_tables |
  | `("describe", T)` | describe_table on T |
  | `("probe", "T.c")` | `SELECT DISTINCT c FROM T [LIMIT n]` |
  | `("peek", T)` | `SELECT * FROM T [LIMIT n]` |
  | `("joinprobe", "A.x = B.y [AND …]")` | select-star join with no filter |

- Anything else is not stored:
  - a string literal, `WHERE`, `GROUP BY`, `ORDER BY`, an aggregate or `CASE`;
  - a submit;
  - a step that errored.
- `_literal_free` rejects any quote or digit in a stored argument. It runs at write time and
  again at render time.
- Each step also stores two values:
  - `used`: whether the final SQL read that table, column or join;
  - the decode tokens the step cost.

  The token count is what the overhead guard prices.
- Store location: `<out>/spec_plans/<db_id>.json`.

**Before each question** (`task_context` → `choose`):

1. **Retrieve.** Take the top-3 earlier plans on the database. The score is Jaccard over
   question+hint words, plus 0.5 × the share of the plan's tables that the question names.
   The score must be at least 0.1.
2. **Skip known steps.** Drop candidate steps whose result the memory block already shows
   (`- Tables:`, `- T(…)`, `- T.c values:`). Spec_reasoning must be listed after the memory
   mechanism. The flag `--spec-dup-memory` turns this off.
3. **Score relevance** in [0, 1]:

   | Step | Relevance |
   |---|---|
   | list_tables | 1 |
   | describe or peek T | 1 if the question names T's name words; 0.6 if it names one of T's columns; else 0 |
   | probe T.c | 1 if the question names c, or a word of the probe's verified output (value overlap); else 0.3 × relevance of T |
   | join | min over its tables |

   Generic words (id, name, total, …) are ignored.
4. **Select.**
   - Order: list_tables, then describes, probes, peeks, joins.
   - A join is selected only if all its tables were selected as describes.
   - At most `max_inject` steps (default 4).
   - `spec_reasoning_rel` also requires relevance ≥ τ (default 0.6).
5. **Verify** against the database. There are no LLM calls in this step.

   | Step | Check |
   |---|---|
   | All | the table(s) exist |
   | describe, list_tables | the output is computed once per table and cached (deterministic) |
   | probe, peek | the query is run and must return rows |
   | join | must pass the key-join check (one side unique, ≥ 90% containment) and then run with rows |

   Database milliseconds are recorded for every check.
6. **Overhead guard.** Each step's expected cost and saving are:

   ```
   overhead_s = verify_db_ms/1000
              + 0.35 ms × [ tokens(turn text) + (1 − relevance) × tokens(observation) ]
   saving_s   = relevance × median_decode_tokens(step in its source plans) × 63 ms
   ```

   - The step is dropped if `overhead_s > 0.25 × saving_s`.
   - The turn text is prefilled instead of decoded.
   - The observation is extra prefill only if the agent would not have taken the step.
     If it would have, the observation would have entered the prompt anyway.
   - So a zero-relevance step is always dropped: its saving is zero.
7. **Inject.** Each accepted step becomes an (assistant turn, `Observation: …`) pair.
   `transform_messages` places the pairs right after the question, at the same position on
   every step, so after the first call they sit in the prefix cache.
   - The turn uses a short neutral Thought (`I need the columns of T.`).
   - With `no_thoughts` in the mechanism list, the turn is Action-only.
   - The model continues from step k and generates only the uncertain remainder:
     - the draft queries;
     - value probes with literals;
     - the submit.

**Logged per question** in `record["spec_reasoning"]`:
- retrieved plans;
- candidates, and steps skipped as known;
- injected steps, with relevance, support, expected tokens and DB ms;
- rejected steps, with the reason (verify or overhead);
- `verify_db_ms`, `prefill_tokens_est`, `exp_saved_decode_tokens`, `overhead_s_est`,
  `exp_saving_s`.

**Not lossless.** The conversation differs from what greedy decoding would have produced, so
accuracy must be measured. Two effects of the unmodified agent loop:
- Injected steps do not count against the 15-step limit. This slightly favours the mechanism.
- Injected steps are not passed to other mechanisms' `observe_step`, so memory does not learn
  from them.

## 3. Offline estimate (no GPU)

The script replays saved heldout trajectories database by database in run order.

- Plans come from the earlier questions only.
- The policies run the mechanism's own `choose()`. Verification uses the real DuckDB files.
- **Counterfactual assumption:** the agent's remaining path is unchanged, and it does not redo
  an injected step. In the mock end-to-end test it does not.
- **Upper bound:** exploration steps whose exact abstract action and argument occur in *any*
  earlier plan.
- **Irrelevant steps:** injected steps the agent did not execute. A second count is injected
  steps on tables the gold SQL does not read. Gold is used for evaluation only.

Full tables, including o1/o2 repeats, the strict and cap-8 policies, and per-kind
breakdowns: `results/analysis/spec_reasoning/summary.md`.

**Upper bound:**

| Run | Exploration steps/q | Predictable from earlier plans | Predictable decode tok/q | Model s/q (×63 ms) | Measured LLM s/q (share) |
|---|---|---|---|---|---|
| v5_baseline | 3.25 | 2.61 (80%) | 171 | 10.8 | 11.2 (29%) |
| v5_combo_ngram | 1.12 | 0.75 (67%) | 40 | 2.5 | 2.2 (16%) |
| v5_ugt_ngram | 0.79 | 0.45 (56%) | 14 | 0.9 | 0.9 (8%) |
| v5_nothink_mem_ngram | 1.92 | 1.54 (80%) | 11 | 0.7 | 0.9 (14%) |

Nearly all of the predictable steps are list_tables and describe_table. No agent value probe
was predictable: the agent's probes carry literals or filters, which are never stored.

**Mechanism (`spec_reasoning_rel`, τ = 0.6, cap 4), heldout 300:**

| Run | Injected/q | Hits/q | Not executed | Not on gold tables | Saved tok/q | Saved model s/q | Saved measured LLM s/q (share) | Extra prefill tok/q | Overhead / saving |
|---|---|---|---|---|---|---|---|---|---|
| v5_baseline | 2.95 | 2.13 | 28% | 23% | 138 | 8.7 | 9.0 (23.6%) | 275 | 0.01 |
| v5_baseline τ = 1.0 | 2.19 | 1.85 | 16% | 12% | 119 | 7.5 | 7.7 (20.4%) | 134 | 0.01 |
| v5_nothink_mem_ngram (dup-memory) | 2.59 | 1.16 | 55% | 24% | 9 | 0.54 | 0.67 (10.7%) | 269 | 0.17 |
| v5_ugt_ngram (dup-memory) | 2.49 | 0.36 | 86% | 26% | 12 | 0.75 | 0.78 (6.8%) | 477 | 0.22 |

**Reading:**

- **Baseline-like agents.** The mechanism captures about 80% of the upper bound: about
  8.7 model-seconds per question, about 23% of LLM time.
  - The overhead is about 0.1 s per question, about 1% of the saving.
  - Verification takes milliseconds of database time. The extra prefill is about
    275 tokens × 0.35 ms.
  - Of the injected steps, 28% are steps the agent would not have taken. Raising τ to 1.0
    halves that (16%) and keeps 86% of the saving.
  - The step cap rarely binds: cap 8 gains almost nothing over cap 4.
- **Configurations with verified memory.** These already deliver the same information as
  notes. With the default skip-known rule, injection almost never fires (≤ 0.05 model s/q).
  - Duplicating memory as turns saves 0.5–0.75 s/q for the no-thought and UGT agents. Those
    agents still re-describe tables that memory lists.
  - The share of injected steps that the agent did not execute is high (55–86%).
  - Overhead stays below a quarter of the saving.
- **Interpretation.** `spec_reasoning` is a turn-format alternative to schema memory. For an
  agent without memory, it removes most exploration decode. On top of memory it is
  incremental and small (≤ about 0.6 s/q net).
- **Open questions** that only a GPU run can answer:
  - whether injected turns change accuracy (anchoring, or skipped reasoning that mattered);
  - whether the model re-runs injected steps anyway.

## 4. Registration

Add to `rr/mechanisms.build_mechanisms` (before the final `else`):

```python
        elif n in ("spec_reasoning", "spec_reasoning_rel"):
            from .spec_reasoning import build as build_spec
            mechs.append(build_spec(n, out_dir, args, names))
```

Optional flags in `scripts/run_agent.py`. Without them, `build` uses the defaults; only the
`*_dupmem` and `cap2` lines of the run list need them.

```python
    p.add_argument("--spec-max-inject", type=int, default=4)
    p.add_argument("--spec-tau", type=float, default=0.6)
    p.add_argument("--spec-dup-memory", action="store_true")
```

Place `spec_reasoning*` after any memory mechanism in `--mechanisms`.

## 5. GPU plan and decision rule

`chtc/runs_v8_specreason.txt`:
- a same-session baseline reference (2 orders);
- `spec_reasoning_rel` on the baseline (2 orders);
- `spec_reasoning` without τ;
- with n-gram decoding;
- with short_thoughts+loop_stop;
- on top of the nothink and UGT memory configurations (dup-memory);
- a cap-2 ablation.

**Keep the mechanism if** both hold on heldout 300:
1. LLM s/q drops by at least 15% versus the same-session reference.
2. Accuracy is not detectably lower: paired bootstrap 95% CI lower bound ≥ −3 points. Across
   orders, the noise is about 3 points (results.md v5).

**Diagnostics to report:**
- the share of injected steps the agent re-executes;
- the multi-action rate, which must stay at baseline (about 0%);
- the realized overhead (`verify_db_ms`, uncached prompt tokens) against the saved decode.
