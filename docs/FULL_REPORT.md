# Reducing LLM Reasoning Cost in Text-to-SQL Agents: full project report

**Team:** Srimathi Ravisankar, Soumyadeep Datta (CS 839, UW–Madison, Fall 2026).
**Covers:** the project from the proposal to 2026-12-01.
**Repository:** https://github.com/sri123vk/text2sql-reasoning-cost, branch `maintained-memory`.

**Conventions:** unless stated otherwise, numbers are on the **300 held-out BIRD questions**. Brackets are paired bootstrap 95% confidence intervals. "LLM s/q" means summed LLM latency per question with 8 databases served in parallel by one GPU.

---

## 1. Problem and thesis

An LLM agent that answers questions about a database (text-to-SQL) works in a loop. Each step, it writes a *Thought*, picks an *Action* (list tables, describe a table, run SQL, submit), and reads the result. Almost all of the cost is the LLM generating text. The agent also re-derives the same knowledge again and again: within one question, across questions on the same database, and across agents working at the same time.

**Thesis.** Agent reasoning can be cut sharply by thinking only when needed, and by reusing what the agent has already learned. Reused reasoning should be handled like a **materialized view** in a database: it records what it depends on, it is verified before it is trusted, it is maintained when the data changes, and it is shared safely between agents.

---

## 2. How the project evolved

| When | What |
|---|---|
| Oct (proposal) | "ProbeLayer": reuse the agent's SQL query results inside the database (caching, derivation, sharing of sub-plans). |
| Oct 22 | The instructor asked whether reusing SQL beats re-running it, and suggested reusing the agent's *thinking* instead. |
| Measurement | The database is **0.13%** of agent time. Even serving every repeated query from a cache would save at most **0.013 s/question**. SQL reuse was dropped and the project moved to reasoning reuse at three scopes. |
| Oct 31 – Nov 1 (v3) | 14 conditions plus a combined configuration on the held-out set. |
| Nov 2–4 | Scope 3 (concurrent agents with a shared fact board), a fair cached-schema baseline, the SQL-reuse analysis (Soumyadeep). |
| Nov 5 / Nov 10 | Midterm presentation and report. |
| Nov 24–30 (v4) | 28 conditions: thinking-time mechanisms, speculative decoding, memory under database changes. |
| Nov 30 | An independent review of the v4 data found a memory bug, a measurement anomaly and over-claimed accuracy. |
| Nov 30 – Dec 1 (v5) | Fixes, verified memory, uncertainty-gated thinking (UGT), repeat runs. |
| Dec 1 | Analysis layer (cost, Pareto, statistics, safety), warehouse-cost model, learned stopping, new baselines, replay/CI, research documents. v6 started on the GPU. |

---

## 3. Setup

**Benchmark.** BIRD dev, converted from SQLite to DuckDB.
- All 798 columns (43.6 M values) were verified identical after conversion.
- 1,426 of the 1,534 gold queries give the same result on both engines; the other 108 are excluded (listed in `bird_meta/excluded.json`).
- From these we drew a 398-question subset with BIRD's difficulty mix (`bird_meta/subset.json`): **98 design questions** for developing mechanisms and **300 held-out questions** for all reported numbers.

**Agent.** A ReAct loop (`rr/agent.py`).
- Four tools: `list_tables`, `describe_table`, `run_sql`, `submit`.
- 15-step limit. Agent queries are read-only.

**Model and serving.**
- Qwen2.5-Coder-7B-Instruct on vLLM 0.31.0, one NVIDIA L4 (24 GB), on GCP.
- Greedy decoding (temperature 0, seed 0, no repetition penalty).
- 8 databases are processed in parallel against one server.

**Metrics.**
- *Execution accuracy (EX):* the agent's final query returns the same rows as the gold query.
- *Cost:* LLM seconds per question, output tokens, steps, prompt tokens not served from the prefix cache, cache hit share, makespan, and $ per 1,000 questions.

**Statistics.**
- Paired bootstrap; McNemar with Holm correction over all comparisons; TOST equivalence tests (±3 points); database-cluster bootstrap.
- Noise floor: identical greedy runs differ on about 27/300 answers, because batched GPU arithmetic is not deterministic.

**Leakage rule.** Memory is built only from the agent's own tool results and outputs, never from gold SQL or BIRD evidence. Thresholds and policies are tuned on the design split only (v5 onwards; some v4 mechanisms were motivated by held-out v3 traces, and this is disclosed in `results.md`).

---

## 4. Where the cost goes (characterization)

| Finding | Number | Source |
|---|---|---|
| Database share of agent time | 0.13% | SQL-reuse analysis |
| Upper bound of any SQL-result cache | 0.013 s/question | same |
| LLM time that is output decoding | ~97% | latency fit |
| Cost per output token vs uncached prompt token | ~63 ms vs ~0.35 ms (R² ≈ 0.98) | `results/analysis/cost` |
| Output tokens that are Thought text (baseline) | 64% | `results/analysis/characterization` |
| Prompt tokens that re-read earlier context | 85% | v3 characterization |
| Exploration that re-derives a fact an earlier question found | 91% | v3/v5 characterization |
| Submits that repeat the last query verbatim (combo) | 81% | trajectory mining |
| `describe_table` calls for tables already in memory (combo) | ~80% | trajectory mining |
| Tool time | ~0.1% | |

**Conclusion.** The cost is generated tokens. The levers are fewer thinking tokens, fewer steps, and cheaper decoding of predictable text.

---

## 5. Results

### 5.1 v3: single mechanisms and the combination (older machine; baseline 43.3%, 6.7 steps, 38.3 s)

| Condition | LLM s/q | Effect |
|---|---|---|
| Prefix caching off (`baseline_nopc`) | 55.1 | Caching saves 30%; computed prompt tokens −87% |
| `short_thoughts` (one-sentence thoughts) | 28.3 | −26% |
| `loop_stop` | 32.0 | −17% |
| `db_memory` (facts as text) | 31.5 | −18%, −1.9 steps |
| `db_memory_prefix` (facts in the cached system prompt) | 31.6 | −17%, −2.2 steps, computed tokens −50% |
| `dedup_actions` | 36.1 | −6%, not significant |
| `mask_obs` | 39.5 | No saving: breaks the prefix cache |
| `error_hints` | 37.6 | EX −3.7 (borderline harm) |
| `schema_upfront` (reference) | 31.2 | −19% |
| **combo** (short thoughts + loop stop + memory prefix) | **18.4** | **−52%**; EX 49.0% |
| No BIRD evidence: memory vs baseline | | EX 27.0 → 34.3% (+7.3 [+2, +13]), −16% time |

### 5.2 Scope 3 (midterm): many agents sharing knowledge

8 concurrent agents, all 11 databases. Data: branch `origin/midterm-data`.

| | No memory | Private memory | Shared board |
|---|---|---|---|
| LLM s/q | 38.7 | 36.9 | 32.0 |
| Accuracy | 43.0% | 45.7% | 50.0% |

- Shared vs private: −4.9 s [−7.7, −2.3].
- 86% of proposed "does not exist" facts were false, so verification is needed.
- Publishing facts immediately breaks the cache (+8.2 s).
- Total wall time did not improve with 8 agents: the GPU was not saturated, and agents waited at a barrier at the end of each database.

### 5.3 v4: thinking-time mechanisms and speculative decoding (same VM; baseline 37.8 s, 43.3%)

| Condition | LLM s/q | EX |
|---|---|---|
| N-gram speculative decoding (vLLM, lossless at temperature 0) | 25.8 (−32%) | 44.7% |
| `adaptive_thoughts` (skip the Thought after easy steps) | 22.0 (−42%) | 49.3% |
| `no_thoughts` (prefill "Action:" every turn) | 15.2\* | 44.3% |
| combo | 18.9 (−50%) | 49.0% |
| combo + n-gram | 12.9 (−66%) | 49.0% |
| combo + `submit_gate` (1-token probe; submit the last query if p ≥ 0.9) | 14.6 | 50.0% |
| combo + `trust_memory` | 16.5 | 53.7%\*\* |
| best combination + n-gram | 9.3 (−75%) | 49.7% |

\* Inflated by one runaway query (about 12.5 s without it).
\*\* Mostly caused by a poisoned memory fact being absent from this run (see 6.1).

**Negative results:**
- **`submit_draft`** (a lossless verified draft of the submit SQL): drafts were accepted 75% of the time, but the verification requests bypass the prefix cache and slowed every other request by ~16%.
- **`branch_on_error`:** +33% tokens for no gain.
- **`plan_cache`:** borrowed SQL misled the agent.
- **`think_before_sql`:** the model never obeyed it (0% compliance).
- **Speculating tool calls:** tools are 0.1% of the time.
- **Suffix decoding:** could not be installed on this vLLM/torch.

### 5.4 Memory under database changes (v4, the materialized-view idea)

**Setup.**
- A workload of 96 meaning-preserving changes: 21 value recodes, 30 column renames, 45 row deletes.
- Every affected gold query was rewritten and checked by execution.
- 115 held-out questions have a rewritten gold query.
- No evidence; each answer is scored against the database as it was at that moment.
- Each fact records its dependencies (catalog, table, column, rows).

| Policy | LLM s/q | EX | Steps |
|---|---|---|---|
| No memory | 39.8 | 27.0% | 7.0 |
| Never updated (stale) | 42.5 (+2.8) | 25.3% | 6.2 |
| Flush on change | 37.0 | 30.0% | 6.0 |
| Invalidate affected | 35.9 | 31.7% | 5.4 |
| **Refresh affected (incremental)** | **31.3 (−8.5 [−12.2, −5.0])** | 31.3% | 4.7 |
| Refresh, grouped layout | 36.0 | 31.0% | 4.8 |

**Safety analysis** (`results/analysis/evo`):
- Under never-updated memory, 75% of questions were shown stale facts. Those questions scored 25.2% vs 31.9% under refresh (p = 0.017; an uncorrected comparison on a selected subset).
- Refresh, invalidate and flush showed 0 stale facts. This holds by construction, because the generator announces what each change touches.
- Refresh costs about 10 ms per change.

**Interpretation.** Memory that is not maintained saves nothing and mostly causes unanswered questions (46 vs 12). Incremental maintenance keeps the saving.

### 5.5 v5: fixes and uncertainty-gated thinking (baseline 37.9 s, 42.3%)

**Changes after the review:**
- **Verified memory** (`db_memory_v5`):
  - a join is stored only if it is a key join on the data;
  - schema facts carry example values;
  - column-location facts are learned from errors.
- **A query that already timed out is not re-run.**
- **UGT:** before each step a 1-token probe reads the probability of the next action. Above the threshold the step skips its Thought; otherwise the agent thinks.
  - Thresholds were set on the 98 design questions only: τ = 0.85 for describe and run_sql (96–97% agreement in-sample); list_tables and submit were never gated.

| Condition (n-gram decoding except the baseline) | LLM s/q | EX |
|---|---|---|
| Baseline (3 question orders: 42.3 / 45.3 / 43.0%) | 37.9 | 42.3% |
| Fair reference: full schema in the cached prompt | 14.4 | 47.7% |
| combo + n-gram (2 orders: 50.0 / 50.0%) | 13.2 | 50.0% |
| Verified memory + trust + submit gate | 10.1 (−73%) | 51.0% |
| **UGT + verified memory** | 11.5 (−70%) | **55.3% (+13.0 [+7, +19])** |
| **No thoughts + verified memory** | **6.3 (−83%)** | 50.0% |
| Echo of earlier turns in the prompt (3 orders: 37.3 / 48.7 / 47.7%) | 11.8 | 37.3% (negative) |
| Typed (slot) thoughts | 16.2 | 34.3% (negative) |

**Output tokens:** 584 → 122 per question (−79%) for the thinking-free configuration.

### 5.6 v6 (running on 2026-12-01)

**Planned runs:**
- repeats of the two best configurations (3 orders);
- a combo ablation (each part alone and in pairs);
- a memory-size sweep;
- semantic-cache and workflow-memory baselines;
- table- vs column-level invalidation;
- single-worker latency;
- false facts injected into the shared board (verification off / row check / strict key-join check).

**First repeats** (all 398 questions, not held-out only):
- no thoughts + verified memory: 53.5% and 52.8%;
- UGT: 51.0% in its first new order.

The held-out tables will be added to `results/v6/` when the queue finishes.

### 5.7 Analysis layer (no GPU; `results/analysis/REPORT.md`)

**$ per 1,000 questions** (L4 at $0.71/h, makespan-based):

| Configuration | $ / 1k questions |
|---|---|
| baseline | 1.50 |
| UGT | 0.39 (−74%) |
| no thoughts + verified memory | 0.22 (−85%) |

Priced as API tokens, the saving is ~50–56%, because n-gram decoding saves time, not tokens.

**Other results:**
- **Memory break-even:** memory pays for itself by question 1–3 of each database.
- **Pareto frontier:** no thoughts + memory (6.3 s, 50.0%), memory + gate (10.1 s, 51.0%), UGT (11.5 s, 55.3%).
- **Statistics:**
  - Of 98 accuracy comparisons, 25 have raw p < 0.05 and 3 survive Holm. The only positive one is the UGT configuration vs baseline.
  - "Accuracy unchanged" passes TOST (±3 points) in only 3 of 98 comparisons, so most claims should read "no detectable change, CI […]".
- **Reasoning elasticity:** cutting free-form thoughts by up to 417 tokens per question changes accuracy by at most ~±1 point. Thinking only when unsure adds 117 tokens for +5.3 points.
- **Characterization:** 64% of output tokens are thoughts. 91% of exploration re-derives earlier facts. In an 8-agent simulation, sharing adds only ~15% beyond each agent's own memory.

### 5.8 Warehouse (two-sided) cost (`results/analysis/warehouse/REPORT.md`)

- Every executed query was priced at BigQuery on-demand rates ($6.25/TiB, 10 MiB minimum per table), using exact per-column bytes.
- **At 1× data,** the warehouse is 1–42% of total cost.
- **At 1000× data (about 1 TiB),** it is 61–99% of total cost.
- **Crossover:** median ~34× data size against the self-hosted LLM.
- **Memory** also cuts warehouse cost: −$11 to −$20 per 1k questions at 1000×.
- **Branching** adds about $9.

### 5.9 Learned stopping (`results/analysis/learned_stop/REPORT.md`)

Logistic models of p(fix) and p(break) plus a remaining-cost model, trained on design only and evaluated by held-out replay:

| Policy | LLM time saved | Δ accuracy |
|---|---|---|
| loop_stop alone | 10.0% | −0.02 |
| learned + loop_stop | **14.8%** | −0.24 |
| Hindsight best possible | 28.5% | |

### 5.10 Failure taxonomy (`docs/failure_taxonomy.md`)

- **Wrong join path** is the largest error class in every configuration (57–76 per run).
- **Poisoned joins** cause 13–19 wrong answers per run in unverified memory runs, and 0 with verification.
- **Over-selected columns:** 42–45 in the baseline, about 21 with no thoughts.
- **Echo failure:** the model copies the *format* of echoed turns, writing two actions per reply. This is the main cause in 56 of 72 lost questions.
- **Stale facts** mainly cause unanswered questions.

---

## 6. Problems found and how they were handled

1. **Poisoned memory (v4).** `join badges.UserId = users.AccountId` returns rows but is wrong. It was shown on 35 of 38 questions of one database, and every answer that used it was wrong. It also explained most of trust_memory's apparent accuracy gain.
   - Fix: a key-join check (`rr/memory_v5.py`).
2. **Runaway query.** One query re-ran 15 times despite the timeout and starved the CPUs, inflating `no_thoughts`.
   - Fix: a timed-out query is never re-run.
3. **Ignored instruction.** `think_before_sql` had 0% compliance. It is reported as a prompt side effect.
4. **Multiple comparisons and noise.** Fixed with Holm correction, TOST, cluster bootstrap and repeat runs.
5. **Lossless drafting cost.** `prompt_logprobs` requests bypass vLLM's prefix cache, so `submit_draft` was dropped. It also crashed vLLM when combined with speculative decoding.
6. **Infrastructure.**
   - L4 stock-outs across 44 zones.
   - A buggy zone-search script briefly created ~28 VMs, which were deleted within minutes.
   - A kernel update broke the NVIDIA driver; it was rebuilt with DKMS and kernel packages are now on hold.
   - Laptop memory pressure killed background jobs.

---

## 7. What the evidence supports (and what it does not)

**Solid:**
- The cost is decoding: generated tokens, not SQL.
- Prefix caching, short or no thoughts, verified memory and n-gram decoding stack: output tokens −79%, LLM time −70 to −83%, $ −74 to −85%.
- Accuracy shows no detectable loss (CIs about ±5 points).
- Verification removes poisoned joins.
- Unmaintained memory loses memory's benefit; incremental refresh keeps it.

**Weaker or to be confirmed:**
- **The +13.0 point UGT gain:**
  - it is the whole configuration vs baseline;
  - the gating increment alone is +4.3 to +5.3 and not significant after Holm;
  - it ran in one order (repeats in v6);
  - the held-out set was reused across design rounds (a fresh pre-registered split is recommended).
- **The evolving-database results** used the older, unverified memory, with one run per policy.
- **"Zero stale facts"** holds by construction under announced changes.
- **The interpretive trust gate's "95%"** is not a true guarantee (`docs/research/theory.md`, R6).
- **Eleven overstated phrasings** are listed in `docs/research/theory.md` §7. Fix them in the final report.

---

## 8. Code map

| Area | Files |
|---|---|
| Agent, LLM client, tools, DB | `rr/agent.py`, `rr/llm.py`, `rr/tools.py`, `rr/db.py`, `rr/mock.py` |
| Scope 1–2 mechanisms | `rr/mechanisms.py` |
| Thinking-time mechanisms | `rr/reasoning_mechs.py`, `rr/submit_mechs.py` (submit gate, UGT, typed thoughts, trust memory, submit draft), `rr/learned_stop.py` |
| Memory | `rr/memory_v5.py` (verified), `rr/maintained_memory.py` (dependency-tracked, maintained), `rr/interpretive_memory.py` (trust-gated interpretations) |
| Sharing | `rr/shared_board.py` (verification, false-fact injection, strict mode), `rr/singleflight.py` |
| Baselines | `rr/baselines.py` (semantic cache, workflow memory), `rr/reflection_baselines.py` (Reflexion- and ReasoningBank-style) |
| Replay | `rr/replay.py` (`--record-llm` / `--replay-llm`) |
| Runners | `scripts/run_agent.py`, `scripts/run_concurrent.py`, `scripts/score.py`, `scripts/compare_runs.py`, `chtc/run_job.sh`, `scripts/run_all.sh`, `chtc/run_v5.sh`, `chtc/run_v6.sh` |
| Workloads | `scripts/make_change_stream.py` → `bird_meta/changes_v1.json`; `scripts/make_zipf_workload.py` |
| Calibration and policies | `scripts/calibrate_ugt.py`, `scripts/train_stop_policy.py` |
| Analysis | `scripts/analysis/make_all.py` (+ `warehouse/run.py`, `failure_taxonomy.py`), `scripts/spec_replay.py` |
| Tests and CI | `tests/run_ci.py` (52 checks, CPU only), `tests/test_*.py`; workflow template in `docs/ci_workflow.yml.example` |

---

## 9. Handoff

**Where the data is:**
- v3 / v4 / v5: `results/v3`, `results/v4`, `results/v5`.
- Per-question export: `final_data/per_question.csv`.
- Scope-3 data: branch `origin/midterm-data`.
- v6 is on VM `rr-v4` (us-central1-a) under `~/runs_v6` and `~/runs_s6`. When it finishes, copy it into `results/v6` the way v4/v5 were copied (HANDOFF.md).

**How to reproduce without a GPU:**
- `python scripts/analysis/make_all.py`
- `python scripts/analysis/warehouse/run.py`
- `python tests/run_ci.py`

**How to run on a GPU:**
- See `chtc/run_v6.sh` and `docs/ARTIFACT_README.md`.
- If a VM boots with a new kernel, rebuild the driver: `sudo apt-get install linux-headers-$(uname -r) && sudo dkms autoinstall -k $(uname -r)`.

**GCP resources:**
- VMs `instance-20261030-205415`, `rr-combo`, `rr-v4` (stopped when idle).
- Snapshots, including `rr-v5-final`.
- Each idle 100 GB disk costs about $10/month. Delete them only after the results are safe in git.

**Open items:**
- Pull v6.
- Fix the overstated claims.
- Run the pre-registered fresh-question confirmation (`docs/research/audit_and_roadmap.md`).
- Run the GPU tests of the new mechanisms (learned stopping, interpretive memory, reflection baselines, Zipf workload).
- Enable CI: needs `gh auth refresh -s workflow`.

**Research documents** (`docs/research/`, `docs/literature_gaps.md`):
- audit and roadmap;
- theory (six formal results);
- generality plan (LiveSQLBench-Lite, Qwen3-8B with thinking on/off, a 32B model, an API model);
- serving speedups (in progress);
- master agenda (in progress).
