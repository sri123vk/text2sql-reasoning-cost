# Research plan (2026-12-01)

## Thesis
**Treat reused agent reasoning like a materialized view.** A reused piece of reasoning has:
- recorded dependencies on the database;
- a check before it is trusted;
- invalidation when the data it depends on changes;
- safe sharing between agents working at the same time.

This is a database-systems answer to an LLM cost problem. Measured in thinking time (decoded tokens and steps), not SQL time.

## Contributions and status
| # | Contribution | Status (where) | Still to do |
|---|---|---|---|
| C1 | **Characterization:** reasoning tokens split by role (schema exploration, value probing, join paths, question interpretation, drafting, repair); repetition within a question, across questions, and across agents | Partly done. Step roles and repetition are measured for BIRD (`scripts/characterize.py`; results.md RQ1: 85% re-read, 91.5% re-derived). Token roles and the cross-agent estimate are in progress (`scripts/analysis/`). | Spider 2.0-Lite and BIRD-Interact (new benchmark adapters plus GPU). |
| C2 | **Typed reasoning pieces with dependencies** | Done for factual pieces (tables, schema, values, joins, failures, column locations), each with column/table/row dependencies (`rr/maintained_memory.py`, `rr/memory_v5.py`). | Interpretive pieces ("urgent means priority=1") as a new fact type. |
| C3 | **Check before reuse:** exact probes for factual pieces, a statistical trust gate for interpretive ones | Exact checks done: key-join check, value checks, catalog checks (`rr/shared_board.py`, `rr/memory_v5.py`). Wrong-join poisoning measured and fixed (v4 to v5). | Shadow-mode trust gate for interpretive pieces. |
| C4 | **Fine-grained invalidation** tied to database changes | Done. Dependency-keyed invalidation and refresh at column/table/row level (`rr/maintained_memory.py`); a 96-change workload with rewritten, execution-checked gold (`bird_meta/changes_v1.json`). Results: refresh −8.5 s/q, while stale memory saves nothing (results.md v4). | Granularity ablation (column vs table level), DuckDB change signatures, distribution-shift changes, safety metric (stale/wrong per 10k queries; in progress). |
| C5 | **Sharing across concurrent agents** | Partly done (scope 3, midterm): verified shared fact board with 8 agents; shared −13% LLM time vs private memory; 86% of "does not exist" facts were false. | Single-flight deduplication of concurrent exploration; wrong-fact injection (robustness); invalidation on the shared board; contrast with KV sharing (KVCOMM). |
| C6 | **Full cost model:** dollars, latency, memory construction cost, break-even | In progress (`scripts/analysis/`): latency model, $/1k questions, Pareto plots, break-even curves. | API-model pricing with prompt caching. |
| C7 | **Thinking-time mechanisms** (the professor's focus) | Done (v4/v5): no-thoughts with verified memory and n-gram gives 6.3 s/q (−83%) at 50.0% accuracy; uncertainty-gated thinking (calibrated on the design split) gives 55.3%. | Repeats; single-worker latency; a learned stopping/routing policy. |

## Evaluation upgrades
- **Statistics:**
  - 3 or more question orders for every headline configuration;
  - paired bootstrap plus database-cluster bootstrap;
  - Holm correction;
  - TOST equivalence tests for "accuracy unchanged".
- **Metrics:**
  - LLM seconds and output tokens;
  - makespan and $ per 1,000 questions;
  - stale/wrong answers per 10,000 queries;
  - Pareto plots of accuracy vs. $ vs. latency.
- **Workloads:**
  - BIRD order and shuffled orders;
  - a Zipf mix of repeated and new questions;
  - schema, value and row drift.
- **Baselines to add:**
  - schema linking up front (CHESS / DIN-SQL style);
  - Agent Workflow Memory / trajectory retrieval (AgentSM style);
  - a semantic cache;
  - plan caching. Done: plan_cache, which did not help.
- **Generality:**
  - a second model size (e.g. Qwen2.5-Coder-32B on an A100/H100);
  - one API model with prompt caching;
  - Spider 2.0-Lite.
  - All of these need budget.

## Repo upgrades
- **Already present:** per-step JSONL traces with token counts; a DuckDB backend; a drift harness (`--change-stream`).
- **To add:**
  - recorded LLM calls for exact replay;
  - one script to regenerate every plot (`scripts/analysis/make_all.py`, in progress);
  - a small CI benchmark (toy databases plus the mock LLM, already used in tests);
  - an artifact-style README.

## Order of work
1. **No GPU (now):** cost model, Pareto, elasticity, C1 token roles, equivalence tests, safety metric on the evolving runs.
2. **Short L4 session (~4 h, ~$3):**
   - repeats of `v5_nothink_mem_ngram` and `v5_ugt_ngram` (2 more orders each);
   - combo pairwise ablations;
   - single-worker latency;
   - wrong-fact injection on the shared board;
   - invalidation granularity (column vs table).
3. **New benchmark and models (budget decision):** Spider 2.0-Lite adapter; a 32B model on a larger GPU; an API model.
4. **Write-up:** workshop paper with C4/C5 as the headline.

## All three sets of suggestions, item by item

Status key: **done**, **partial**, **running** (no-GPU analysis in progress), **planned-L4** (short L4 session, ~$3), **budget** (needs a bigger GPU, API spend or a new benchmark), **writing**.

### Set 1
| Suggestion | Status | Where / plan |
|---|---|---|
| 1a. Multiple seeds | partial | Repeats by question order: baseline ×3, combo_ngram ×2, ugt_echo ×3 (v5). The two best configs ×3: planned-L4. |
| 1a. Two GPU models | budget | L4 only so far. Second GPU: an A100 or T4 session. |
| 1b. CIs for all comparisons, including combo | done / running | Paired bootstrap on every table (results/v4, results/v5). Holm, McNemar, TOST and database-cluster bootstrap are running. combo vs baseline is now +7.7 [+2, +13] in v5. |
| 1c. Ablation inside the combo (singles and pairs) | partial | Singles exist (v3). The three pairs (short+loop, short+mem, loop+mem): planned-L4. |
| 2. Reuse taxonomy by scope | writing | A table in the paper. Mechanisms and open questions per scope are listed in the Contributions table above. |
| 3. Database execution cost (BigQuery/Snowflake bytes) | planned (no GPU) | Simulate bytes scanned from DuckDB plans for every executed query in the traces; give a two-sided cost (LLM + warehouse) per config. |
| A. Learned loop stopping (small router, marginal gain vs. cost) | partial | Training-free versions done: loop_stop, UGT. A learned stop/route classifier, trained on design traces from logprob/step features, is a new item. |
| B. Cross-agent reasoning market with freshness | partial | Shared fact board done (scope 3, 8 agents). Freshness and invalidation on the board, and hit-rate/cost/accuracy under concurrency: planned-L4. |
| C. Compressing reasoning traces | partial | mask_obs (breaks the cache), short/typed/no thoughts, UGT: measured. Which trace parts are compressible without hurting SQL correctness (by step role): running in the C1 analysis. |
| D. Accuracy–cost Pareto and "reasoning elasticity of accuracy" | running / budget | The frontier and elasticity for the 7B are running. Across model sizes (0.5B router, 7B, 32B/70B): budget. |
| E. Hybrid LLM + warehouse cost optimization | planned (no GPU) | Same as item 3, plus picking per question the config that minimizes total cost. |

### Set 2
| Suggestion | Status | Where / plan |
|---|---|---|
| Fill the TBD tables | done | results.md has v3, v4 and v5 complete. |
| 1. Cost model that predicts savings in advance and checks the prediction | running | Latency model (~62 ms per output token, R² 0.98), tokens by step role and question position. Next: predict each mechanism's saving from the baseline traces and compare with the measured runs. |
| 2. Memory correct under database changes | done / running | `rr/maintained_memory.py`, `bird_meta/changes_v1.json`, evo runs (results.md v4). Staleness rate and the safety metric are running. DuckDB catalog and row-count signatures: next. |
| 3. Policy for reuse / verify / re-explore, with regret and Pareto | partial | UGT and submit_gate are the training-free versions. A learned reuse/verify/re-explore policy is new. |
| 4. KV-level reuse | partial | db_memory_prefix (cached per database), cache-friendly layouts (append vs. grouped), prefix-hit metrics in every run, shared prefixes across 8 agents (scope 3). Comparison with SGLang RadixAttention: budget (another serving stack). |
| 5. Scope 3 as a coordination problem; inject wrong facts | planned-L4 | Wrong-fact injection on the shared board (rate of poisoned facts vs. spread and accuracy), with verification on and off. |
| Generality: 3 models, Spider 2.0 / BIRD-Interact | budget | — |
| Baselines: schema linking up front (CHESS/DIN-SQL), Agent Workflow Memory, reflection memory | partial | Schema up front and cached schema done (v3, v5). AWM/trajectory retrieval: plan_cache is the closest (no gain). AWM-style and reflection memory: planned-L4 (2 runs). |
| Stats: seeds, noise floor, equivalence test | partial / running | Noise floor (baseline_rep, three baseline orders) done. TOST is running. |
| Ablations: memory size, question order, learning curves by position | partial / running | Order: v5 o1/o2. Learning curves by position: running (break-even curves). Memory-size sweep (budget 1k/2k/4k/8k chars): planned-L4. |
| Failure analysis: when memory hurts | partial | Found: poisoned join fact, stale facts, anchoring on echoed answers (v5 echo), over-selected columns. A written taxonomy with counts: writing. |
| Suggested order (TBDs, cost model, v5 benchmark, models, write-up) | following | This plan follows that order. |

### Set 3
C1–C6 are covered in the Contributions table at the top. Remaining items:

| Suggestion | Status | Where / plan |
|---|---|---|
| Baselines: verbatim cards, AgentSM-style retrieval, ReasoningBank, plan caching, semantic cache, Ada-SQL | partial | Plan caching done (no gain); trajectory echo is close to verbatim retrieval (hurt accuracy). Semantic cache and ReasoningBank-style memory: planned-L4. Ada-SQL: check the paper, then budget. |
| Zipf workload of repeated and new questions | planned (no GPU to build, L4 to run) | A sampler over the BIRD questions with paraphrased repeats; measures cache value under realistic repetition. |
| Safety metric: stale or wrong answers per 10k queries | running | Evo runs. |
| 3+ seeds, Pareto plots of accuracy vs. $ vs. latency, per-component ablation | partial / running | — |
| Open models on vLLM plus one frontier API model | partial / budget | vLLM done (7B); API model: budget. |
| Repo upgrades: per-step JSONL with tokens, DuckDB backend, drift harness | done | — |
| Repo upgrades: config-driven experiments | partial | Run lists in `chtc/*.txt` plus CLI flags. |
| Repo upgrades: recorded LLM calls for exact replay | planned | — |
| Repo upgrades: one script for all plots | running | `scripts/analysis/make_all.py` |
| Repo upgrades: small CI benchmark | partial | Toy databases plus the mock LLM tests exist; add a CI workflow. |
| Repo upgrades: README written as a paper artifact | planned | — |

## Caveat on cited work
The suggestions mention papers ("Crystallization", AgentSM, "Reasoning Contraction", KVComm, TokenDance, BIRD-Interact numbers). Check each title, venue and figure against the actual paper before citing; some came from search snippets only.
