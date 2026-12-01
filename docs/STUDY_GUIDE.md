# Study guide: Reducing LLM Reasoning Cost in Text-to-SQL Agents

Use this guide to understand every part of the project and to prepare for the presentation and its questions. Read it top to bottom once, then use sections 6–7 as a cheat sheet.

---

## 1. The problem in one paragraph

A text-to-SQL agent answers a question about a database by looping: it **thinks** (writes a Thought), **acts** (lists tables, describes a table, runs SQL, or submits), and **observes** the result. We measured where the time goes. The database is only 0.13% of it; almost everything is the LLM **generating tokens**. The agent also keeps re-deriving the same knowledge, within a question, across questions on the same database, and across agents. So the project asks two things:
- How can the agent think less?
- How can what it already worked out be reused safely?

---

## 2. Background concepts

### 2.1 How LLM inference costs time
- **Prefill vs. decode.**
  - *Prefill* processes the prompt. It is done in parallel, so it is cheap per token: about 0.35 ms per uncached token here.
  - *Decode* generates the output one token at a time. Each token needs a full pass over the model weights, so it is about 63 ms per token here.
  - That is why output tokens dominate the cost: about 97% of LLM time.
- **KV cache.** The keys and values computed for earlier tokens are stored, so they are not recomputed at each new token.
- **Prefix caching** (vLLM's automatic prefix caching). If a new request starts with exactly the same tokens as an earlier one, their KV is reused.
  - It saved 30% here.
  - It only works for an **identical prefix**. Editing text in the middle of a prompt (as `mask_obs` did) breaks it for everything after the edit.
- **Batching.** The server decodes several requests together. On an L4 at batch 8, decoding is limited by memory bandwidth, so extra requests are almost free. The flip side is that timings depend on load.
- **Speculative decoding.** A cheap drafter guesses several next tokens, and the big model checks them all in one pass. At temperature 0 the output is the same as without speculation (up to floating-point effects).
  - *N-gram / prompt lookup* drafts by copying text that already appears in the prompt. It is built into vLLM, needs no extra model, and saved 32% here.
  - *Suffix decoding* also copies from earlier requests. It could not be installed on our vLLM version.
  - *EAGLE / draft models* use a trained drafter.

### 2.2 Agents and text-to-SQL
- **ReAct** (Yao et al., ICLR 2023): interleaving reasoning (Thoughts) with actions (tool calls).
- **BIRD** (Li et al., NeurIPS 2023): a text-to-SQL benchmark with realistic databases. Each question comes with an *evidence* hint.
- **Execution accuracy (EX):** the predicted query returns the same set of rows as the gold query.
- **DuckDB:** an embedded analytical database. We converted BIRD from SQLite to DuckDB and verified that the answers match.

### 2.3 Statistics used
- **Paired bootstrap CI.** Resample the same questions with replacement and recompute the difference between two runs. The 95% interval is the middle 95% of those differences. "Significant" means the interval excludes 0.
- **McNemar test.** Compares two runs on the same questions using only the *discordant* questions: right in one run, wrong in the other.
- **Holm correction.** With many tests, some look significant by chance; 98 tests at α = 0.05 give about 5 false positives. Holm adjusts the p-values. Only the UGT configuration vs. baseline survived.
- **TOST (equivalence test).** To claim "no change", you must show the difference lies *inside* a margin (±3 points). Failing to find a difference is not the same as showing there is none.
- **Database-cluster bootstrap.** Resample whole databases, because memory makes errors correlated within a database. It gives wider and more honest intervals.
- **Noise floor.** Two identical greedy runs disagree on about 27 of 300 answers, because batched GPU arithmetic is not deterministic. Accuracy differences of 3–4 points can be noise.
- **Pre-registration and design/held-out split.** Tune on design questions and report on held-out. Reusing the held-out set across many design rounds weakens it, which is why a fresh split is recommended.

### 2.4 The database ideas behind the thesis
- **Materialized view:** a stored query result that must be *maintained* when its base data changes.
- **Incremental view maintenance (IVM):** update only what a change affects, instead of recomputing everything. Our "refresh affected facts" is IVM applied to agent memory.
- **Dependencies / provenance:** what a derived result was computed from. Our facts record a table, column or rows.
- **Cache consistency:** how stale a cached value may be. Options include strong consistency, bounded staleness, TTL and invalidation. This matters for the shared board.
- **Shared scans / multi-query optimization:** do common work once for many consumers. Single-flight deduplication is the agent analogue.
- **Optimistic concurrency control:** proceed, then validate before committing. "Re-check facts at submit time" is the analogue.

---

## 3. Every mechanism in one line

**Scope 1: within one question.**
- **Prefix caching:** reuse the KV of identical prompt prefixes. −30%.
- **short_thoughts:** ask for one-sentence Thoughts. −26%.
- **loop_stop:** stop after 4 errors in a row, or the 3rd identical action, and submit the last good query. −17%.
- **dedup_actions:** answer a repeated action from its earlier result. Small gain.
- **mask_obs:** hide old observations. *Backfired*: it breaks the prefix cache.
- **error_hints:** add hints after SQL errors. *Hurt* accuracy slightly.
- **adaptive_thoughts:** skip the Thought after easy steps. −42%.
- **no_thoughts:** never write a Thought; the turn is pre-filled with "Action:". −60% or more, with no detectable accuracy loss.
- **submit_gate:** after a query returns rows, a 1-token probe asks "will you submit?". If p ≥ 0.9, submit that query directly. Saves about 4 s.
- **UGT (uncertainty-gated thinking):** a 1-token probe gives the next action's probability. Skip the Thought if confident, think otherwise. Thresholds are set on design questions only.
- **learned_stop:** a learned rule: stop when the expected gain from continuing is less than its expected cost. Adds 4.8 points of savings on top of loop_stop.
- **N-gram speculative decoding:** a server feature. −32%.
- **Negative results:** submit_draft (verification bypasses the cache), branch_on_error, typed thoughts, tool-call speculation.

**Scope 2: across questions on one database.**
- **db_memory / db_memory_prefix:** facts the agent found (tables, columns, values, joins, names that don't exist), stored and shown to later questions. The prefix version sits in the cached system prompt.
- **Verified memory (v5):** keep a join only if it is a key join on the data; add example values; learn column locations from errors.
- **Maintained memory:** each fact records its dependencies. When the database changes: never update (stale), flush everything, invalidate affected facts, or refresh affected facts (IVM).
- **Interpretive memory:** mappings such as "female" → `gender = 'F'`, published only after later questions confirm them (a trust gate) and retracted if contradicted.
- **Baselines:** plan cache, semantic answer cache, Agent Workflow Memory-style workflows, Reflexion-style lessons, ReasoningBank-style strategies.
- **Negative result:** *echo*, copying earlier turns into the prompt. The model copied their format and lost accuracy.

**Scope 3: across concurrent agents.**
- **Shared fact board:** one cached block of verified facts read by all agents. −13% vs. private memory.
- **Publish policies:** immediately (breaks the cache), after each question, or every K questions.
- **False-fact injection:** a faulty agent proposes wrong facts, tested under no verification, a row check and a strict key-join check. In the mock test, strict rejected all 12.
- **Single-flight:** identical concurrent tool calls run once. Saves database work, not LLM time.

---

## 4. Key numbers to remember

| What | Number |
|---|---|
| Database share of agent time | 0.13% |
| Cost per output token / per uncached prompt token | ~63 ms / ~0.35 ms |
| Output tokens that are thoughts (baseline) | 64% |
| Exploration that re-derives earlier facts | 91% |
| Baseline (v5) | 37.9 s/q, 42.3% (3 orders: 42.3–45.3%) |
| Midterm combo | 18.4 s/q (−52%), 49.0% |
| Combo + n-gram | 13.2 s/q, 50.0% |
| No thoughts + verified memory + n-gram | **6.3 s/q (−83%)**, 50.0%; output tokens 584 → 122 (−79%) |
| UGT + verified memory + n-gram | 11.5 s/q (−70%), **55.3% (+13.0 [+7, +19])**, the only gain that survives Holm |
| $ per 1,000 questions (L4) | 1.50 → 0.39 (UGT) → 0.22 (no thoughts) |
| Memory break-even | by question 1–3 of each database |
| Changing databases: refresh vs. no memory | −8.5 s/q [−12.2, −5.0] |
| Stale memory | saves nothing; 75% of questions see stale facts |
| Poisoned join | wrong in every answer that used it; 0 with verification |
| Shared board vs. private (8 agents) | −13% LLM time |
| Learned stop + loop_stop | 14.8% time saved at −0.24 points |
| Warehouse share of total cost | 1–42% at 1× data; 61–99% at 1000× |

---

## 5. The story in five slides

1. **The cost is thinking.** Generated tokens, not SQL: 0.13% of time is the database, and each output token costs about 63 ms.
2. **Think less.** Short, adaptive or no Thoughts, plus a submit gate and n-gram decoding. Output tokens fall 79% with no detectable accuracy loss.
3. **Reuse what was learned, but verify it.** Memory cuts steps; a key-join check removes poisoned facts.
4. **Maintain it like a view.** Under database changes, incremental refresh keeps the saving, while stale memory loses it and leaves questions unanswered.
5. **Rigor.** Repeats, Holm correction, equivalence tests, $ per 1,000 questions, and negative results with explanations.

---

## 6. Likely questions and good answers

- **"Isn't speculative decoding just a server feature, not your contribution?"**
  Yes. We use it as an engine feature and report it separately. Measured in tokens, our mechanisms alone cut 79%; against a baseline that also uses n-gram decoding, the time saving is about 76%.
- **"Is accuracy really unchanged?"**
  We say "no detectable change": the differences are inside ±5-point confidence intervals. Most do not pass a ±3-point equivalence test, so we avoid saying "equal". The one Holm-significant gain is the UGT configuration vs. baseline. Its gating part alone is +4–5 points and not significant after correction.
- **"Why does removing thoughts not hurt?"**
  For this 7B model and task, most thoughts restate the question or narrate the next action. When the next action is uncertain, thinking helps, which is what UGT exploits. The failure taxonomy shows over-selected columns *drop* with fewer thoughts.
- **"How do you know memory facts are correct?"**
  They come only from the agent's own tool results. Joins are kept only if they are key joins on the data; values and "does not exist" claims are checked against the database. We found and fixed a poisoned join that was wrong every time it was used.
- **"What if the database changes?"**
  Each fact records what it depends on. Each change announces what it touches, and only the affected facts are refreshed, which costs about 10 ms per change. Memory that is not maintained saves nothing.
- **"Why didn't 8 concurrent agents finish faster overall?"**
  The GPU was not saturated, and agents waited at the end of each database. Per-question cost fell, but wall time is limited by scheduling. Fixing that is future work: removing the barrier and cache-aware scheduling.
- **"Is the held-out set overused?"**
  Yes, it was reused across design rounds. A pre-registered run on about 400 fresh BIRD questions is the planned confirmation.
- **"Would this generalize?"**
  One model and one benchmark so far. Planned: Qwen3-8B with thinking on and off (a reasoning model, where thinking costs even more), a 32B model, LiveSQLBench-Lite, and an API model for the cost model.
- **"What about API pricing?"**
  Priced as API tokens, the saving is about 50–56%, because n-gram decoding saves time, not tokens. We report both views.
- **"What is novel compared with agent-memory papers?"**
  Prior agent memory (AgentSM, Agent Workflow Memory, ReasoningBank, Mem0) does not keep memory valid against a changing database or measure the reasoning cost it saves. Invalidation work (PACMI and others) relies on the LLM to state dependencies. We tie invalidation to the database's change stream, as in materialized-view maintenance, and measure the saving.

---

## 7. Glossary

| Term | Meaning |
|---|---|
| EX | Execution accuracy |
| LLM s/q | Summed LLM latency per question |
| Prefill / decode | Processing the prompt / generating output tokens |
| Prefix cache | Reuse of KV for an identical prompt prefix |
| N-gram speculation | Draft tokens copied from the prompt, verified in one pass |
| UGT | Uncertainty-gated thinking: think only when the next action is uncertain |
| Submit gate | 1-token probe that submits the last query when the model is sure |
| Verified memory | Facts checked against the database before they are stored |
| Maintained memory | Facts with dependencies, refreshed when the data changes |
| Interpretive fact | A question-wording → SQL mapping that a query cannot check |
| Shared board | Verified facts shared by concurrent agents in one cached block |
| Holm / TOST / McNemar | Multiple-testing correction / equivalence test / paired test on discordant answers |
| Makespan | Wall time to finish a whole run |
| IVM | Incremental view maintenance |

---

## 8. Reading list (start here)

1. ReAct (Yao et al., ICLR 2023): the agent loop.
2. BIRD (Li et al., NeurIPS 2023): the benchmark.
3. vLLM / PagedAttention (Kwon et al., SOSP 2023): serving, KV cache, prefix caching.
4. Liu et al., "Supporting Our AI Overlords: Redesigning Data Systems to be Agent-First" (CIDR 2026): the motivation, and the open problem of keeping agent memory up to date.
5. SuffixDecoding (Oliaro et al., NeurIPS 2025) and prompt-lookup decoding: speculation from history.
6. Agent Workflow Memory (Wang et al., ICML 2025), ReasoningBank (arXiv 2509.25140), Reflexion (Shinn et al., 2023): agent memory baselines.
7. Chain of Draft (arXiv 2502.18600): concise reasoning.
8. Materialized view maintenance (Gupta & Mumick, *Materialized Views*, 1999) and DBToaster: IVM background.
9. `docs/literature_gaps.md`: our positioning against 2025–2026 work.
10. `docs/research/theory.md`: the formal results we can claim.

---

## 9. How to study this repo in two hours

1. Read `docs/FULL_REPORT.md` (30 min).
2. Skim `rr/agent.py` and one mechanism each from `rr/submit_mechs.py` (UGT) and `rr/maintained_memory.py` (20 min).
3. Open `results/analysis/REPORT.md` and the Pareto plot (15 min).
4. Read `docs/failure_taxonomy.md` (15 min).
5. Rehearse section 6 above out loud (20 min).
6. Skim `docs/research/audit_and_roadmap.md` §1–2 for the honest strengths and weaknesses (20 min).
