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

## Caveat on cited work
The suggestions mention papers ("Crystallization", AgentSM, "Reasoning Contraction", KVComm, TokenDance, BIRD-Interact numbers). Check each title, venue and figure against the actual paper before citing; some came from search snippets only.
