# A taxonomy of reasoning reuse in a text-to-SQL agent

This note organises every reuse mechanism in the repository by **scope** (within one
question, across questions on one database, across concurrent agents) and by **what is
reused** (KV prefix, step budget and thoughts, facts, interpretations, workflows and
answers). For each cell it names the mechanism, the measured effect and the open question.
It then maps reuse onto materialized views. All numbers come from `results.md` (v3/v4/v5)
and `results/analysis/REPORT.md`. They are held-out (300 questions), Qwen2.5-Coder-7B on
one L4, with 95% paired-bootstrap CIs unless noted. "LLM s" is per question at 8 databases
in flight. Accuracy changes that do not survive Holm correction are marked n.s.

## 1. Where the reusable work is (C1, baseline traces)

| Repetition | Measured (v5 baseline) | Source |
|---|---|---|
| Re-read context per call | 85% of prompt tokens were in the previous call's prompt; prefix caching serves 86% of prompt tokens | results.md v3, REPORT §1 |
| Within a question | 19% of steps repeat an earlier action exactly, 5% are near-identical SQL; together 28% of output tokens | REPORT §4 |
| Across questions (same DB) | 91% of exploration facts re-derive what an earlier question already found; that is 27% of output tokens | REPORT §4 |
| Across agents (simulated, 8 agents) | 73% of fact derivations were made earlier by another agent, but 58% by the same agent, so sharing adds 15% beyond private memory. Another 18% happen at the same time and need single-flight | REPORT §4 |
| What the tokens are | 64% of output tokens are Thought text; one output token costs as much as about 150–300 uncached prompt tokens (63 ms vs 0.2–0.4 ms) | REPORT §1, §4 |

Reasoning cost is mostly an **output-token** problem. Reuse pays when it removes steps or
decoded tokens. Saving prompt tokens alone pays little once prefix caching is on.

## 2. The taxonomy (paper table)

Effect columns: Δ LLM s/q, then Δ accuracy (EX points) vs the reference named in brackets.

| Scope | What is reused | Mechanism in this repo | Measured effect | Open question |
|---|---|---|---|---|
| **1. Within a question** | KV prefix (the conversation so far) | vLLM automatic prefix caching (`--enable-prefix-caching`; `baseline` vs `baseline_nopc`) | −16.8 s (−30%) [−20.0, −13.7]; uncached prompt tok 9,696 → 1,268; acc +1.3 n.s. | Largest single saving, but it is the engine's, not the agent's. How do the other mechanisms keep it (e.g. append-only memory, no context rewriting)? |
| 1 | KV prefix vs context compression | `mask_obs` (replace old observations) | +1.2 s n.s.; cache-hit share 0.864 → 0.748, computed prompt tok +48% | Compression that does not rewrite the cached prefix (e.g. masking only the uncached tail) |
| 1 | Decoded tokens already in context | n-gram (prompt-lookup) speculative decoding (`SPEC=ngram`) | baseline −32% (1.41× at batch 8, 1.74× at batch 1); combo 18.9 → 12.9 s; equivalent accuracy (TOST ±3: combo_ngram vs combo) | Self-hosting only: no saving under per-token API billing. Draft sources other than the prompt (suffix trees across questions) |
| 1 | Step budget | `loop_stop` (stop after 4 errors in a row or a 3rd identical action, fall back to the last query that ran); `dedup_actions` | loop_stop −6.4 s (−17%), −0.84 steps, acc −0.7 n.s. (the only "unchanged" claim that passes TOST, cluster CI); dedup −2.2 s n.s. | A learned stop/route policy (marginal accuracy gain per step) |
| 1 | Thoughts (reasoning tokens) | `short_thoughts`, `no_thoughts`, `adaptive_thoughts`, `ugt` (think only when a 1-token next-action probe is uncertain; thresholds set on the design split) | short −10.0 s (−26%), −166 output tok, acc −0.3 n.s.; no_thoughts −417 tok, acc +1.0 n.s.; UGT vs no-thoughts +117 tok for +5.3 pts [0.0, +11.0] | Which thought tokens buy accuracy? Elasticity is about 0 for blanket thinking and +4.6 pts per 100 tokens for gated thinking |
| 1 | Repair / drafts | `error_hints`, `branch_on_error`, `submit_draft` | error_hints −3.7 pts [−7, −0.0] (+8/−19 flips), no saving; branch +33% tokens, no gain; submit_draft accepted 75% but saves nothing (prompt-logprob requests bypass the prefix cache) | Verification that costs less than the decode it replaces |
| **2. Across questions (one DB)** | Facts (tables, schema, values, joins, failures) as text | `db_memory` (notes in the first user turn, written from the agent's own tool results) | −6.8 s (−18%), −1.87 steps, acc +0.0 n.s.; without BIRD evidence +7.3 [+1.7, +12.7] (cluster CI [+3.2, +11.6]) | Retrieval by word overlap misses tables the question never names |
| 2 | Facts as a shared KV prefix | `db_memory_prefix` (append-only system-prompt block, cached across questions) | −6.7 s (−17%); uncached prompt tok −639 (−50%) vs −226 for text memory; acc +5.0 n.s. | Layout for cache survival under updates (append vs grouped: §3) |
| 2 | Verified facts | `db_memory_v5` (key-join check, example values, column-location facts) + `trust_memory` | v5_mem_ngram 10.1 s (−73% vs baseline), 51.0% (+8.7, Holm n.s.); removed the poisoned `badges.UserId = users.AccountId` join (v4: shown on 35/38 codebase_community questions; poisoned-join wrong answers 18–19 per combo run → 0) | Verification for interpretive pieces, which have no exact probe |
| 2 | Facts + gated thinking | `v5_ugt_ngram` | 11.5 s (−70%), 55.3% (+13.0 [+7.3, +19.0], Holm p = 0.0016): the only accuracy gain that survives correction | Single order so far. v6 repeats are running |
| 2 | Facts, no thoughts | `v5_nothink_mem_ngram` | 6.3 s (−83%), $0.22 per 1k questions vs $1.50, 50.0% (+7.7 n.s.) | Single order so far |
| 2 | Facts under database change | `maintained_memory` (dependency keys at column/table/row level; policies none/flush/invalidate/refresh) on a 96-change stream | refresh −8.5 s [−12.2, −5.0] vs no memory, 0 stale facts shown, ~10 ms per change; never-updated memory +2.8 s (saves nothing), 75% of questions see an invalid fact, 25.2% vs 31.9% (refresh) on the exposed questions (p = 0.017) | Granularity (column vs table: v6 running); changes that shift distributions without touching a fact's defining query |
| 2 | Schema (reference, not learned) | `schema_upfront`, `schema_prefix` | v3 schema_upfront 31.2 s, 49.0%; v5 schema_combo_ngram 14.4 s, 47.7%; learned memory beats the cached full schema after about 7 questions | When is learning cheaper than shipping the catalog? Wide schemas (Spider 2.0) |
| 2 | Interpretations ("urgent means priority = 1") | none yet. Evidence hints play this role (no-evidence memory +7.3) | — | A typed interpretive fact with a statistical trust gate (C2/C3) |
| 2 | Workflows / plans | `plan_cache` (plan of a similar earlier question); `workflow_memory` (Agent Workflow Memory style, v6) | plan_cache: no gain; workflow_memory: v6 running | Which workflows transfer across questions on one DB? |
| 2 | Answers / trajectories | `--memory-echo-chars` (the agent's own earlier turns echoed into the cached block); `semantic_cache` (v6) | echo: 37.3 / 48.7 / 47.7% over three orders vs 55.3% without (−12.7 vs combo, Holm p = 0.011); typed thoughts + echo 34.3%. The model copies the echo's compressed trace format (§3 of failure_taxonomy.md), and answer copying is rare | Verbatim reuse needs a different format and a validity check. Semantic cache: v6 running |
| **3. Across concurrent agents** | Facts on a shared board | `rr/shared_board.py` + `scripts/run_concurrent.py` (8 agents, verified publication) | shared −13% LLM time vs private memory (scope-3 pilot); 86% of unverified "does not exist" facts were false | Robustness to injected false facts (`--inject-false`, `--verify strict`: v6 running); invalidation on the board |
| 3 | KV prefix shared by agents | same system prompt + shared memory block across 8 agents (vLLM prefix cache) | measured as prefix-hit rate in the scope-3 pilot | Contrast with KV-level sharing systems (KVCOMM-style); needs another serving stack |
| 3 | Concurrent exploration | single-flight deduplication of identical exploration in flight | upper bound: 18% of baseline fact derivations are concurrent-only (simulated) | Implementation and measurement (planned) |
| — (DB side) | SQL results | none (analysis only: `scripts/sql_reuse_analysis.py`) | DB time is 0.13% of LLM + DB time; SQL-level result reuse could save ≤ 0.013 s per question | Matters only with warehouse pricing (bytes scanned); planned two-sided cost model |

Reading the table:
- **Scope 1** savings are large and add up (combo −52% in v3; with n-gram decoding −66%).
  They come from the serving engine and from shorter decoding, not from reusing content.
- **Scope 2** reuses content. It cuts steps (6.7 → 3.2–4.4 per question) and pays for
  itself by question 1–3 of each database (REPORT §1 break-even). Accuracy depends on the
  quality of what is reused:
  - unverified joins poison answers;
  - stale facts lower accuracy on exposed questions;
  - verbatim trajectories make the model copy their format.
- **Scope 3** is second-order once private memory exists. In simulation, sharing adds 15%
  beyond private memory. Its main problem is consistency (false and stale facts spreading),
  not hit rate.

## 3. Reasoning reuse as materialized views

The thesis (`docs/research_plan.md`) treats a reused piece of reasoning as a materialized
view over the database. It has a defining query, recorded dependencies, a check before use,
maintenance when base data changes, and safe sharing. The table maps each database concept
to its counterpart here.

| DB concept | Reasoning-reuse counterpart | In this repo | Evidence |
|---|---|---|---|
| View definition (defining query) | The probe that produced a fact: `describe_table`, `SELECT DISTINCT col`, a join that returned rows, a binder error | Each fact in `rr/mechanisms.py` / `rr/memory_v5.py` stores its kind and keys; `maintained_memory.refresh` re-runs the defining query | Refresh re-runs about 2.5 defining queries per change, and about 80% return the same answer (REPORT §6) |
| Materialization | Writing the fact into the per-DB store and the cached prompt block | `db_memory_prefix` / `db_memory_v5` append-only block | −50% uncached prompt tokens vs text memory |
| Query rewriting using views (answering from the view instead of base tables) | The agent skips exploration because the fact is in its prompt | `trust_memory` instruction; the mock LLM skips known steps | Steps 6.7 → 3.2–4.4; facts re-derived per question 3.1 → 0.6–0.8 |
| Dependency tracking (lineage) | Column/table/row/catalog keys per fact | `fact_deps()` in `rr/maintained_memory.py` (`col:t.c`, `table:t`, `rows:t`, `catalog`) | 0 dependency-stale facts under every maintained policy |
| Integrity constraints / verification before use | Key-join check (uniqueness + ≥90% containment), "does not exist" only if no table has the name, value checks | `DBMemoryV5._key_join`, `shared_board --verify strict` | Poisoned-join wrong answers 13–19 per run in the unverified-memory runs (v3 combo, v4 combo/best, v5 combo_ngram) → 0 in the `db_memory_v5` runs (they never show a join that fails the check). 86% of unverified failure facts on the board were false |
| View maintenance: full recompute | `flush` (drop the store on any change) | `--maintain-policy flush` | 0 stale; 37.0 s/q (fewer facts kept: 7.0 vs 12.3 in store) |
| Invalidation | Drop affected facts | `--maintain-policy invalidate` | 0 stale; 35.9 s/q |
| Incremental maintenance | Re-run only the affected defining queries | `--maintain-policy refresh` | 0 stale; 31.3 s/q (−8.5 s vs no memory); ~10 ms per change (<0.01% of LLM time) |
| No maintenance (stale view) | Never-updated memory | `--maintain-policy none` (`evo_stale`) | 5.4 dependency-stale and 1.63 content-invalid facts shown per question; no time saving; −5 to −7 pts on exposed questions |
| Maintenance granularity | Column- vs table-level dependency keys | `--maintain-granularity column\|table` | v6 running |
| Physical layout and buffer reuse | Fact order in the cached block decides how much of the KV prefix survives an update | `--memory-layout append\|grouped` (values facts last) | grouped kept the prefix longer in the unit test but measured 36.0 vs 31.3 s/q (n.s.); layout is a knob, not a win |
| Shared views / multi-user consistency | A fact board read and written by concurrent agents | `rr/shared_board.py` (publication policy: per question, epoch, immediate) | −13% LLM time vs private memory; false-fact injection pending (v6) |
| Single-flight / shared scans | Agents that need the same fact at the same time | planned | upper bound 18% of derivations |
| View selection (what to materialize) | Memory budget and fact kinds | `--memory-prefix-budget-chars`, `--memory-kinds` | budget sweep 1k/2k/8k: v6 running |
| Cost model / break-even | When a view pays off | `scripts/analysis/cost_model.py` | memory pays off by question 1–3 per database; stale memory never breaks even on 5/11 databases |

Where the analogy breaks:
1. **The view is consumed by a stochastic reader.** A correct fact can still be misused
   (wrong-join answers are the largest structural failure class with or without memory).
   A cached item can also change the reader's behaviour beyond its content: the echo block
   changed the model's output format.
2. **Some views have no defining query.** Interpretations ("urgent means priority = 1") and
   workflows come from the question's semantics, not from a probe. They need statistical
   verification (a shadow-mode trust gate), not an exact recheck.
3. **The cost being saved is decoding, not scanning.** The view's value is the output tokens
   and steps it removes, which is why KV placement (prefix vs notes) and maintenance that
   keeps the prefix stable matter as much as the content.
