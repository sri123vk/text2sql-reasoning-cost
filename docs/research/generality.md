# Generality Evaluation: Benchmarks, Models and Budget

Status: plan, 2026-12-01. Nothing here has been run. All prices and specs were checked on the web on
2026-12-01 (URLs inline); re-check them before spending. "Measured" means taken from this repo's own
logs (`results/v5/run_v5.log`, HANDOFF.md); "estimate" means an extrapolation that a pilot must confirm.

## 0. Summary

- **Benchmark to add first: LiveSQLBench-Base-Lite (SQLite release).** It has 270 tasks on 18 local
  SQLite databases, exactly 15 per database (10 SELECT and 5 data-management). The databases are
  small (about 2.4 MB each), so there is no Docker or cloud warehouse. It is CC BY-SA 4.0, and gold
  SQL plus test cases come by automatic email reply. Each database also has a hierarchical knowledge
  base of business definitions, which gives us the "interpretive pieces" (C2/C3) that BIRD lacks.
  The same databases underlie Mini-Interact, BIRD-Interact-Lite and BIRD Mini-Dev V2, so this one
  adapter is also most of the path to BIRD-Interact. Adapter: about 2 days. GPU: about 1.2 L4-hours
  for the 4 headline configs with the 7B model.
- **Second, cheap and recognizable: Spider 2.0-Lite, local SQLite part only.** That is 135
  questions on 30 databases, with public gold result CSVs for all 135. Questions per database are
  few (median 3), so it tests scope-1 and thinking-time mechanisms more than cross-question reuse.
  The BigQuery and Snowflake parts, Spider 2.0-Snow and Spider 2.0-DBT are out of budget or out of
  scope.
- **Models.** Use three, all on cheap hardware:
  - Qwen2.5-Coder-7B (already run).
  - Qwen3-8B (FP8) on the L4, with thinking mode on and off. This is the reasoning-model test: the
    same weights with and without thinking.
  - Qwen2.5-Coder-32B (bf16), the same family as the 7B, on one RTX PRO 6000 (96 GB, GCP G4) at
    spot price ($1.74/h in us-central1). This costs less than an A100 or H100 and is about as fast
    as or faster than the 7B on the L4 (estimate, from memory bandwidth).
- **API leg.** One cheap model with explicit cache control: Claude Haiku 5.5 at $0.10/$0.50 per
  MTok, where cache is on or off per request, so this tests the cost model. One with automatic
  caching: DeepSeek flash or gpt-5.4-nano. 100–200 questions per benchmark cost under $1 per
  config without thinking.
- **Minimal matrix.** 3 open models × 2 benchmarks × 4 configs, plus thinking on/off for Qwen3-8B
  and a 2-model API check. The estimate is about 18–23 L4-hours, 4–6 G4-hours and $3–8 of API:
  **about $35–50 on-demand, or about $18–28 on spot instances** (section 3).
- **Quick wins.** Some cost $0:
  - Re-score the existing held-out runs against BIRD's corrected dev set. 211 of the 300 held-out
    questions have identical inputs; 32 of those have changed gold SQL.
  - Re-price the existing traces under API price sheets.

  A $2–5 L4 session can run the Qwen3-8B think/no-think pilot and the LiveSQLBench 7B baseline.

---

## 1. Benchmarks

Our study needs three things from a benchmark:
- **(a) many questions per database**, so that cross-question reuse has something to reuse;
- **(b) local execution**, because a warehouse bill would change the budget;
- **(c) execution-based scoring** that we can reproduce.

For reference, our BIRD subset has about 36 questions per database (398 over 11).

### 1.1 Spider 2.0-Lite / Spider 2.0-Snow / Spider 2.0-DBT

Source: <https://github.com/xlang-ai/Spider2> (MIT license); paper:
<https://arxiv.org/abs/2411.07763> (ICLR 2025 oral).

**Composition.** I counted from `spider2-lite/spider2-lite.jsonl` on 2026-12-01.

| Setting | Tasks | Engine | Cost to run |
|---|---|---|---|
| Spider 2.0-Lite | 547: BigQuery 214 (`bq`, `ga`, `sf_bq` ids), Snowflake 198, **SQLite 135 (`local` ids)** | mixed | BigQuery is billed per byte scanned ("some cost incurred" per README) |
| Spider 2.0-Snow | 547, all on Snowflake | Snowflake | Free account from the authors, but the README reports the evaluation account was **suspended on 2026-08-12**. You can host the data in your own Snowflake account. |
| Spider 2.0-DBT | 68 | DuckDB + dbt | Local. These are dbt-project code-agent tasks (build and transform models), **not single-query text-to-SQL**. |

**Local part (the only part that fits our budget).**
- **Size.** 135 questions on **30 SQLite databases**. One zip, `local_sqlite.zip` (435 MB), from
  the Google Drive link in `spider2-lite/README.md`.
- **Questions per database.** The median is 3:
  - bank_sales_trading 15, IPL 11, city_legislation 10, f1 9;
  - Brazilian_E_Commerce 8, oracle_sql 8, modern_data 7, sqlite-sakila 7;
  - 13 databases have 5 or more questions (101 questions between them);
  - 11 databases have only 1 or 2.
- **External knowledge.** 13 of the 135 local questions reference an `external_knowledge` markdown
  document.

**Gold format and scoring.** Source:
<https://raw.githubusercontent.com/xlang-ai/Spider2/main/spider2-lite/evaluation_suite/evaluate.py>.
- **Gold results.** Gold is stored as CSV results, `evaluation_suite/gold/exec_result/<id>.csv` or
  `<id>_a.csv`, `<id>_b.csv`, ... A prediction is correct if it matches *any* gold variant. All 135
  local ids have gold CSVs (328 files including variants).
- **Gold SQL.** Gold SQL is public for only 24 of the 135 local ids. The README asks that it not be
  used for training.
- **Matching rule.**
  - It works by column containment: every gold column, optionally restricted to `condition_cols`,
    must equal *some* predicted column, so extra predicted columns are allowed.
  - `ignore_order` sorts each column independently.
  - Numbers match within an absolute tolerance of 0.01, and NaN is treated as 0.
  - Empty results score 0.
- **Execution.** Local predictions are executed on the SQLite file, copied into memory.
- **Lenient metric.** The column-wise comparison is more lenient than BIRD's set equality: rows need
  not align across columns. Report it as the official metric, and optionally also BIRD-style set
  equality.

**Fit for cross-question reuse.** Weak. Only about 5 databases have 8 or more questions. The
mechanisms whose benefit grows with question position (db_memory, verified memory) will have little
room to work. Good fit for scope-1 and thinking-time mechanisms (no_thoughts, UGT, n-gram), and the
"Spider 2.0" name helps reviewers.

**Adapter effort.** Low to moderate, about 1–1.5 days.
- `prepare_bird.py` needs only a flat-layout path option (`<dir>/<db>.sqlite` instead of
  `<dir>/<db>/<db>.sqlite`). The `stored_type` copy already handles SQLite typing.
- No gold-SQL parity step is possible (gold SQL is mostly withheld). Scoring is on results, so
  DuckDB execution is fine if values survive the conversion. Sanity-check by re-running the 24
  public gold SQLs on DuckDB.
- A new scorer, `scripts/score_spider2.py`, ports `compare_pandas_table` and
  `compare_multi_pandas_table` (about 80 lines; pandas or plain Python).

**Runtime.** About 135 questions, harder than BIRD. Estimate about 0.4 L4-h for baseline with the
7B, and about 1.0 L4-h for the 4 headline configs.

**Expected accuracy.** Spider 2.0 is hard. The leaderboard top was 5.7% in November 2024 and over
72% in April 2026, but for frontier agents
(<https://developers.redhat.com/articles/2026/06/16/evolution-agentic-ai-and-text-sql>). A 7B ReAct
agent will likely be in single digits, which is a floor risk for accuracy claims, though not for
cost metrics.

**Spider 2.0-Snow / BigQuery part.** Not recommended now:
- Snowflake access is disrupted (README news, 2026-08-12).
- BigQuery bytes are billed. 1 TB/month is free in the sandbox, but GA4 and patents questions scan
  a lot.
- The median is 2 questions per database (152 databases for 547 tasks). I counted this from
  `spider2-snow.jsonl`.

### 1.2 BIRD-Interact (and Mini-Interact)

Sources:
- repo <https://github.com/bird-bench/BIRD-Interact>;
- paper <https://arxiv.org/abs/2510.05318> (ICLR 2026 oral, <https://www.iclr.cc/virtual/2026/oral/10007487>);
- Mini-Interact <https://huggingface.co/datasets/birdsql/mini-interact>.

**What it measures.** Multi-turn text-to-SQL with *ambiguous* queries and a user simulator.
- **c-Interact:** fixed conversational protocol; the clarification budget equals the number of
  ambiguities plus a "patience" term.
- **a-Interact:** the agent chooses between asking the simulator and probing the database, under
  the budget B = 6 + 2·m_amb + 2·λ_pat. Environment probes cost at most 1, user actions at least 2.
- **Sub-tasks.** Each task has a priority sub-task (with the ambiguities) and a follow-up sub-task,
  released only if the first passes and depending on the state from phase 1.
- **Metrics.** Success rate per sub-task, plus a normalized reward (70/30 split).
- **Difficulty.** GPT-5 reaches 8.67% (c-Interact) and 17.00% (a-Interact) follow-up success rate.

**Engine and setup.**
- **Full and Lite.**
  - Full: 600 tasks, 22 databases.
  - Lite: the README says 270 tasks on 18 databases; the paper says 300.
  - Both run on PostgreSQL through `docker compose`.
  - Gold SQL and test cases are withheld; request them by email to bird.bench25@gmail.com with the
    subject tag.
  - The user simulator is an LLM. The paper studies GPT-4o and Gemini-2.0-Flash backbones, and there
    is no official local simulator ("SFT/RL a user simulator" is on the roadmap).
  - The README reports an average cost per task of about $0.04–0.29 (c-Interact) and $0.06–0.60
    (a-Interact) with API models.
- **Mini-Interact.**
  - SQLite, no Docker, 300 tasks, CC BY-SA 4.0. Gold is by automatic email.
  - Counted from `mini_interact.jsonl`: **26 databases with 10–17 tasks each**. These are the
    LiveSQLBench databases plus 8 more.
  - Queries are deliberately ambiguous (`amb_user_query`), so a user simulator is required.

**Fit for cross-question reuse.** Good on database repetition, and the interaction adds a new reuse
target: clarifications ("by 'signal quality' the user means SNQI") are interpretive facts that could
be reused across later questions. But interaction is a confound for our cost metrics: user turns
cost budget and the simulator's tokens. Treat it as phase 3.

**Adapter effort.** High for Full/Lite: PostgreSQL in Docker, a new backend in `rr/db.py`, a
simulator, a phase-2 state machine. Moderate for Mini-Interact *once LiveSQLBench is in*, because
the databases are the same: add an `ask_user` tool and a simulator client, about 3–4 days.

**Runtime and cost.** Mini-Interact with a local 7B agent and a cheap API simulator:
- Simulator: about 300 tasks × about 3 calls × about 3k tokens, roughly 3M tokens, under $1 on
  Haiku 5.5, gpt-5.4-nano or DeepSeek flash.
- Agent: about 1–1.5 L4-h per config (estimate).

### 1.3 LiveSQLBench (recommended first)

Sources:
- repo <https://github.com/bird-bench/livesqlbench>;
- SQLite release <https://huggingface.co/datasets/birdsql/livesqlbench-base-lite-sqlite>
  (CC BY-SA 4.0, last modified 2026-05-25);
- news <https://bird-bench.github.io/>.

| Version | Tasks | Databases | Engine | Notes |
|---|---|---|---|---|
| Base-Lite | 270 (180 SELECT "Query", 90 "Management"/CRUD) | 18 | PostgreSQL (Docker) **and SQLite** | each database has a hierarchical knowledge base (HKB) and column-meaning file |
| Base-Full v1 (2025-09) | 600 | 22 | PostgreSQL | noisier schemas, colloquial queries |
| Large-v1 (2026-03) | 480 | 18 (about 54 tables / 1K columns each) | PostgreSQL | about 84K-token prompts, **"Business Rule Drift"** |

**What I checked in `livesqlbench_data_sqlite.jsonl`.**
- 270 tasks, **exactly 15 per database** (10 Query and 5 Management each).
- Fields: `query`, `conditions` (decimal / distinct / order), `difficulty_tier`, `category`, and
  withheld `sol_sql`, `test_cases` and `external_knowledge`.
- Per database: `<db>_template.sqlite` (about 2.4 MB for `alien`), `<db>_kb.jsonl` (HKB entries with
  `children_knowledge` dependencies), `<db>_column_meaning_base.json` and `<db>_schema.txt`.

**Ground truth.** Email bird.bench25@gmail.com with subject
`[livesqlbench-base-lite-SQLite GT&Test Cases]`; the reply is automatic. **A team member must send
this**; I did not.

**Scoring.**
- Query tasks use a "soft" execution match driven by `conditions`: rounding to 2 decimals,
  list comparison when ordered, set comparison otherwise.
- Management tasks use custom test cases.
- For usage, the SQLite card points to the BIRD Mini-Dev repo (<https://github.com/bird-bench/mini_dev>),
  whose V2 is exactly "500 BIRD SELECT + these 270".

**Dialect note.** The SQLite port changed 20+ queries (SQLite has no custom functions), and scores
shift between dialects: o3-mini 47.78 on PostgreSQL vs 42.59 on SQLite.

**Fit for our study.** The best of the candidates.
- 15 questions per database (10 for SELECT-only) is fewer than BIRD's about 36, but enough to see a
  position effect over 10 questions.
- **The HKB is a ready-made source of interpretive pieces.** A question like "SNQI by weather
  condition" requires a KB definition (SNQI = SnrRatio − 0.1·|NoiseFloorDbm|). Whether a definition
  found by question 3 is reused correctly at question 7 is exactly the open C2/C3 item ("interpretive
  pieces", "trust gate").
- **The Management tasks are agent-issued writes.** They give a natural, benchmark-native
  database-change workload for C4: invalidation when the agent itself changes the data. This is a
  later step, since `rr/db.py` deliberately refuses writes from agent SQL today.
- **Large-v1's "Business Rule Drift"** is a published drift workload that matches the
  maintained-memory thesis. It is a stretch goal: PostgreSQL only, and 84K-token prompts do not suit
  a 32K-context 7B model.
- **Contamination.** Data from 2025 onward is newer than Qwen2.5-Coder's training data (2024).

**Accuracy expectation (floor risk).**
- The official Base-Lite leaderboard (PostgreSQL) lists Qwen2.5-Coder-32B at about 15.75% (via
  <https://llm-stats.com/benchmarks/livesqlbench> and the site).
- A 2026 preprint summary reports fine-tuned Qwen3-8B and Qwen3-14B at 24.8% and 28.5% on the SQLite
  version. This is unverified, and I only saw a secondary summary.
- Expect a 7B baseline around 10%. With 180 SELECT tasks, accuracy CIs will be about ±4–5 points.
  Frame accuracy as "no detectable change" with TOST, and make cost the primary outcome, as on BIRD.

**Runtime.** Estimate about 1.2 L4-h for the 4 headline configs with the 7B (180 tasks, about 1.5× a
BIRD question). About 0.6 L4-h if run on the SELECT tasks only at baseline.

**Concrete adapter plan** (about 2 days of work, no GPU until step 6):

1. **Data (no new script logic).**
   - `git clone https://huggingface.co/datasets/birdsql/livesqlbench-base-lite-sqlite` into its own
     data directory.
   - After the gold email, merge the GT fields with the repo's `integrate_gt_data.py`, run as data
     only. Treat downloaded code as untrusted and read it first.
2. **`scripts/prepare_livesql.py`** (new, about 120 lines, mostly reusing `prepare_bird.py`).
   - Import `copy_by_stored_type` from `prepare_bird.py` and convert each `<db>_template.sqlite` to
     `<out>/duckdb/<db>.duckdb`.
   - Write a `tasks.json` in our schema:
     - `question_id = instance_id`, `db_id = selected_database`, `question = query`;
     - `evidence = ""`, `gold_sql = sol_sql`, `difficulty = difficulty_tier`;
     - plus `category`, `conditions`, `preprocess_sql`, `clean_up_sqls`.
   - Keep `category == "Query"` only for the first version (180 tasks). Order within a database is
     the instance number, which defines memory order like BIRD's order.
   - Copy `<db>_kb.jsonl` and `<db>_column_meaning_base.json` to `<out>/kb/`.
3. **Knowledge access**, `rr/tools.py`. LiveSQLBench gives the model the KB. Two conditions:
   - `kb_tool` (default): a new tool, `lookup_knowledge <term>`, does keyword search over the KB and
     returns matching entries plus their `children_knowledge`. It keeps the explore-and-reuse
     paradigm: KB lookups become a new step role (`kb_lookup`) in `rr/sqlutil.py` and a new
     memory-fact kind (`interpretation`) in `rr/memory_v5.py`.
   - `kb_upfront` (reference, like `schema_upfront`): the whole KB in the system prompt. It is
     about 6k tokens for `alien` (25 KB of JSON), so it is cacheable per database. This doubles as a
     prefix-caching test.

   `SYSTEM_PROMPT` in `rr/agent.py` gets one optional tool line. Keep BIRD's prompt byte-identical
   when the tool is off.
4. **Gold parity.**
   - Run `scripts/check_parity.py` with a new `--gold-field sol_sql` option. Gold SQL is SQLite;
     execute it on the SQLite template and on DuckDB. The script already transpiles failures with
     sqlglot.
   - Write `parity.json`, and list exclusions in `livesql_meta/excluded.json` as for BIRD (expect
     more than BIRD's 7%, because of SQLite-specific views and functions).
   - Fallback: for a database with heavy exclusions, run the agent with `--engine sqlite`. The
     harness supports it; only `error_hints`' DuckDB message regexes are engine-specific.
5. **Scorer.**
   - Add `--scorer livesql` to `scripts/score.py` (or create `scripts/score_livesql.py`).
   - Port the Query comparison from the LiveSQLBench / mini_dev evaluation code:
     - round floats to 2 decimals when `conditions.decimal` asks;
     - apply DISTINCT when `conditions.distinct` asks;
     - ordered list vs set comparison by `conditions.order`.
   - Unit-test it on gold-vs-gold and on 5 hand-made wrong answers in `tests/`.
6. **Subset and split.** `make_subset.py --n 180` keeps all tasks; the existing 25% design split
   gives about 45 design and 135 held-out tasks. Then run a 30-question pilot with the 7B (5 minutes)
   before the full runs.
7. **Packing.** `chtc/pack.sh` gets a second data tarball (`livesql_duckdb.tar.gz`), and
   `run_job.sh` reads `BIRD_DIR` as is. Point it at the new directory with `BIRD_DIR=livesql`.
8. **Later.**
   - Management tasks through a writable per-run copy (already used for the evolving runs). Agent
     writes go through `apply_change` and trigger `maintained_memory` invalidation, which is the C4
     test.
   - Mini-Interact: same databases, plus `ask_user` and a simulator.

### 1.4 BIRD Mini-Dev

Source: <https://github.com/bird-bench/mini_dev>, CC BY-SA 4.0.
- **Contents.** 500 SELECT questions selected from BIRD dev, on the same 11 databases, in SQLite,
  MySQL and PostgreSQL. V2 (July 2025) adds the 270 LiveSQLBench-Lite tasks. A corrected release came
  out on 2026-10-28.
- **Metrics.** EX, R-VES (efficiency) and Soft-F1.
- **Fit.** It overlaps our BIRD subset (same databases and questions), so it adds **dialect**
  generality (MySQL/PostgreSQL), not new databases.
- **Related work.** "Iteration Without Elaboration" (<https://arxiv.org/abs/2608.22651>, Aug 2026)
  reports a simple ReAct agent at 84.5% on corrected mini-dev, up to 8× faster than elaborate
  pipelines. Cite it to support studying a plain ReAct agent.
- Low priority as a benchmark.

### 1.5 BEAVER and other enterprise benchmarks

- **BEAVER.** Paper <https://arxiv.org/abs/2409.02038>, v3 dated 2026-05-13; data
  <https://huggingface.co/datasets/beaverbench/beaver-query> and `beaver-table` (MIT, gated by an
  accept-terms click).
  - v3 has 9,128 question–SQL pairs over 812 tables in 19 domains.
  - "SOTA agentic frameworks using GPT-5.2 achieve only 10.8%."
  - The databases come as a MySQL dump. A DuckDB import is possible with DuckDB's mysql extension
    via a temporary MySQL server, or by converting the dump.
  - **Fit.** Many questions per warehouse, which is good for reuse. But a 7B model would sit at
    about 0%, and the conversion is nontrivial. Not now.
- **EntSQL** (<https://arxiv.org/abs/2606.03363>, Jun 2026). 1,066 Chinese–English examples in 5
  business domains; the knowledge lives in long enterprise documents. The best system reaches 15.9%.
  No data link on the abstract page.
- **DevRev NL2SQL** (<https://arxiv.org/abs/2609.04641>, Sep 2026). 900 queries over nested
  enterprise schemas, with a "cost-aware" single-generation agent. Not released, as far as the
  abstract page shows. Cite it as related work on cost-aware NL2SQL.
- **CORGI** (<https://arxiv.org/abs/2510.07309>). Synthetic business databases modelled on
  DoorDash/Airbnb-style companies.

### 1.6 2026 agentic and data-agent benchmarks

| Benchmark | What | Fit |
|---|---|---|
| DAB, Data Agent Benchmark (<https://arxiv.org/abs/2603.20576>, code <https://github.com/ucbepic/DataAgentBench>) | 104 queries, 17 datasets, 4 DBMSs; multi-database plus unstructured text; best agent 57% pass@1 | About 6 queries per dataset; heavy multi-engine adapter. Related work. |
| EnterpriseMem-Bench (<https://arxiv.org/abs/2605.26394>, May 2026) | 300 multi-turn sessions / 1,400 turns on BIRD-financial, SEC EDGAR, Northwind; per-turn "memory-critical" labels | Closest published work on **memory** in text-to-SQL, but within a session, not across questions. **Must cite and contrast.** Repo link not confirmed. |
| LiveSQLBench-Large-v1 (Mar 2026, <https://bird-bench.github.io/>) | 480 tasks, industrial-scale schemas, business-rule drift | Good C4 story; PostgreSQL and 84K-token prompts. Stretch. |
| DII v1.0 "Muscle" (Nov 2026, same site) | 500 data tasks in Harbor sandboxes (200 public) across 7 categories | Broader than SQL. Not a fit. |
| BIRD-Critic-SQLite (Mar 2026) | 500 SQLite user issues (debugging) | A different task. Not a fit. |
| DySQL-Bench (ACL 2026 Findings, <https://aclanthology.org/2026.findings-acl.1654.pdf>) | multi-turn, state-changing (CRUD) | Related to C4; not checked in detail. |
| "Text-to-Big SQL" (<https://arxiv.org/abs/2602.21480>, EuroMLSys '26) | argues for accuracy plus warehouse cost and latency metrics at scale | Supports reviewer item "two-sided LLM + warehouse cost". Cite. |

**No benchmark I found targets reuse across questions on the same database.** This gap supports our
framing. EnterpriseMem-Bench is the nearest, and it is within-session.

### 1.7 Benchmark comparison

| Benchmark | Local? | Questions / database | Gold access | Adapter effort | Reuse fit | 4-config 7B runtime (estimate) |
|---|---|---|---|---|---|---|
| BIRD dev (current) | yes | about 36 | public | done | high | 1.7 L4-h (measured) |
| **LiveSQLBench-Lite-SQLite** | yes (small) | 15 (10 SELECT) | automatic email | about 2 days | **high, plus interpretive KB** | about 1.2 L4-h |
| Spider 2.0-Lite local | yes (435 MB) | median 3 (max 15) | public result CSVs | about 1–1.5 days | low | about 1.0 L4-h |
| Mini-Interact | yes | 10–17 | automatic email | +3–4 days after LiveSQL | high, but interaction confounds | about 4–6 L4-h + <$1 simulator |
| BIRD-Interact Full/Lite | Docker PostgreSQL | about 15–27 | email | about 1–2 weeks | high | API simulator $ |
| Spider 2.0-Snow / Lite-BQ | no | median 2 | partial | high | low | warehouse $ |
| Spider 2.0-DBT | yes (DuckDB) | — | — | different task | none | — |
| BIRD Mini-Dev | yes | about 45 | public | about 0.5 day | same databases as ours | about 2 L4-h |
| BEAVER v3 | MySQL dump | high | gated | high | high, but floor at about 0% | — |

---

## 2. Models

### 2.1 What fits on one L4 (24 GB, Ada sm89) with vLLM 0.31

**vLLM 0.31.0.** Release notes at <https://github.com/vllm-project/vllm/releases/tag/v0.31.0> (5
Oct). They list no model removals. Two changes matter:
- `quantization="fp8"` now redirects to `fp8_per_tensor`;
- the hybrid-model flag `--enable-mamba-fine-grained-prefix-cache` was renamed to
  `--enable-mamba-shared-prefix-checkpoint`.

The latest release is v0.34.0 (16 Nov). Stay on 0.31 for comparability.

**Memory budget.** Weights plus KV cache must fit in about 21–22 GB (at `--gpu-memory-utilization
0.9`), with room for 8 concurrent agents at 32K context. bf16 7–8B is about 15–16 GB of weights,
which leaves little KV. Prefer FP8, which the L4 supports natively (Ada), or AWQ for 14B.

| Model | Weights on L4 | Fits? | vLLM | Thinking control | Notes |
|---|---|---|---|---|---|
| Qwen2.5-Coder-7B-Instruct (current) | bf16 about 15 GB | yes | yes | none | baseline model |
| **Qwen3-8B** (`Qwen/Qwen3-8B-FP8`) | about 9 GB | **yes** | yes (reasoning parser `qwen3`) | `chat_template_kwargs={"enable_thinking": false}`; `/think` and `/no_think` soft switches | **same weights with and without thinking**: the key reasoning-model test |
| Qwen3-14B (`Qwen/Qwen3-14B-FP8` or `-AWQ`) | FP8 about 15–16 GB; AWQ about 9 GB | AWQ yes; FP8 tight (little KV) | yes | same as 8B | FP8 block-wise needs compute capability ≥ 8.9, which the L4 meets (<https://huggingface.co/Qwen/Qwen3-14B-FP8>) |
| Qwen2.5-Coder-14B-Instruct-AWQ (official Qwen AWQ) | about 9–10 GB | yes | yes | none | the cleanest size step within the family |
| Qwen3.5-9B (Feb 2026, <https://huggingface.co/Qwen/Qwen3.5-9B>) | bf16 about 19 GB, or an FP8 variant | FP8 yes | yes (≥ 0.17) | `enable_thinking` only (no `/think` soft switch) | **hybrid Gated-DeltaNet: prefix caching works differently** (see below) |
| Llama-3.1-8B-Instruct | about 16 GB bf16 / 8 GB FP8 | yes | yes | none | a different family; weak at SQL; useful only as a "different family" point |
| DeepSeek-R1-Distill-Qwen-7B / -14B | 15 GB / AWQ 9 GB | yes | yes (parser `deepseek_r1`) | always thinks | known to follow tool formats poorly; secondary |
| gpt-oss-20b (MXFP4) | about 13.7 GiB | **uncertain on Ada** | vLLM recipe lists H100/H200/B200; Ampere works via Marlin MXFP4; Ada "work in progress" (<https://recipes.vllm.ai/openai/gpt-oss-20b>); an L4 success report exists (<https://dev.to/ratibor78/running-openais-gpt-oss-20b-with-128k-context-on-a-single-l4-gpu-27ac>) | `reasoning_effort` low/medium/high | try it only in a 10-minute smoke test |
| DeepSeek-Coder-V2-Lite (16B MoE) | bf16 32 GB; community AWQ only | marginal | yes | none | from 2024 and superseded; skip |
| Qwen3.6-35B-A3B / Qwen3.5-35B-A3B (MoE) | 4-bit about 19–20 GB | very tight | yes | thinking | not on the L4 |

**Hybrid-attention caveat for Qwen3.5 / Qwen3.6.** These models mix linear (Gated-DeltaNet) and
full attention layers. Prefix caching in vLLM caches only whole blocks, about 528–784 tokens for
these models (<https://github.com/vllm-project/vllm/issues/40696>), and needs
`--mamba-cache-mode align` (<https://docs.lmcache.ai/recipes/qwen3_5.html>).
- Our cost model assumes token-granular prefix reuse ("85% re-read").
- **Use pure-transformer Qwen3 for the main matrix.**
- A Qwen3.5-9B run would be an interesting *secondary* result: does the reuse story hold when KV
  reuse is coarse? But it is a confound for the main comparison.
- `run_job.sh`'s cache probe (`cached_tokens > 0`) would probably pass, but it measures something
  different.

### 2.2 Bigger models (32B / 70B)

GCP on-demand and spot prices, us-central1, per VM with the GPU included, from
<https://gcloud-compute.com/> (data dated 2026-11-29). Bandwidth figures are approximate NVIDIA
specs; verify them.

| VM | GPU | On-demand $/h | Spot $/h (us-central1) | Cheapest spot seen | Memory bandwidth (approx.) | Fits |
|---|---|---|---|---|---|---|
| g2-standard-4 (current) | L4 24 GB | 0.71 | **0.42** | 0.30 (asia-northeast3) | about 0.3 TB/s | ≤ 14B quantized |
| **g4-standard-48** | **RTX PRO 6000 Blackwell, 96 GB** | 4.50 | **1.74** | 1.23 (us-east1, us-west1) | about 1.6–1.8 TB/s (unverified) | **32B bf16 with large KV; 70B FP8 (about 70 GB) tight** |
| a2-highgpu-1g | A100 40 GB | 3.67 | 2.20 | 1.73 (us-west4) | about 1.6 TB/s | 32B AWQ/GPTQ (FP8 only as W8A16 on Ampere) |
| a2-ultragpu-1g | A100 80 GB | 5.07 | 3.04 | 1.84 (us-east5) | about 2.0 TB/s | 32B bf16 |
| a3-highgpu-1g | H100 80 GB | 11.06 | 6.59 | 1.14 (europe-north1; suspicious, verify) | about 3.35 TB/s | 32B bf16; 70B FP8 tight |

Sources:
- <https://gcloud-compute.com/g2-standard-4.html>
- <https://gcloud-compute.com/g4-standard-48.html>
- <https://gcloud-compute.com/a2-highgpu-1g.html>
- <https://gcloud-compute.com/a2-ultragpu-1g.html>
- <https://gcloud-compute.com/a3-highgpu-1g.html>
- G4 announcement: <https://cloud.google.com/blog/products/compute/introducing-g4-vm-with-nvidia-rtx-pro-6000>

**Recommendation.** Run **Qwen2.5-Coder-32B-Instruct in bf16 on one RTX PRO 6000 (G4) at spot
price.** That keeps the model family of our 7B and adds no quantization confound.
- The estimate is decode bandwidth-bound: 64 GB of weights / about 1.7 TB/s is about 38 ms per token
  at batch 1, against 7B bf16 on the L4 at 15 GB / 0.3 TB/s, about 50 ms. The repo measured about 62
  ms per output token at batch 8 on the L4.
- So **a 32B run on G4 should take about the same wall time as the 7B on the L4, at about 2.5× the
  hourly spot price.**
- The harness already resumes after preemption (`run_job.sh` retries; finished questions are kept).
- Run a 20-question throughput pilot first to replace this estimate.
- **70B** (Llama-3.3-70B, or Qwen2.5-72B in FP8 at about 72 GB) would fit on the 96 GB G4 only with
  a small KV cache. Use an H100 at $6.59/h spot, about 1.5–2 h per benchmark cell, or skip it. A
  32B point plus the 7B and 14B is enough for a size trend.
- Also consider Qwen3-32B (thinking toggle) on the same G4. That gives the reasoning-model test at
  scale for about $3 per benchmark.

### 2.3 API models with prompt caching (to test the cost model)

Prices are per 1M tokens (MTok), standard tier, checked 2026-12-01.

| Provider / model | Input | Cached input | Output | Caching mechanics |
|---|---|---|---|---|
| Claude Haiku 5.5 (`claude-haiku-5-5`) | $0.10 (≤ 100K prompt) | about 0.1× read; writes 1.25× (5-min TTL) or 2× (1 h) | $0.50 | **explicit** `cache_control`, min 512-token prefix; cache on or off per request |
| Claude Sonnet 5.5 | $2.00 | $0.10 read (0.05×); write 1.25× / 2× | $10.00 | explicit; thinking off via `thinking: {type: "between_tools"}` |
| Claude Opus 5.5 | $4.00 | $0.20 read (0.05×) | $20.00 | thinking cannot be disabled; effort only (default `medium`) |
| gpt-5.4-nano / gpt-5.4-mini | $0.20 / $0.75 | $0.02 / $0.075 (about 90% off) | $1.25 / $4.50 | automatic; Batch about 50% off |
| gpt-6.2-astra (flagship) | $8.00 | $0.40 (95% off) | $40.00 | automatic |
| Gemini 3.8 Flash | $0.75 (2026; $1.50 from 2027) | $0.075, plus storage $0.50/MTok/h for explicit caches | $3.75 | implicit and explicit |
| DeepSeek flash (off-peak / peak) | $0.15 / $0.30 miss | **$0.003 / $0.006 hit (98% off)** | $0.60 / $1.20 | automatic; thinking is the default and can be switched off |

Sources:
- Claude: the claude-api reference bundled with Claude Code, pricing table cached 2026-11-03
  (Haiku 5.5's cache-read price is given there as "about 0.1×"; confirm it on
  <https://platform.claude.com/docs/en/about-claude/pricing>).
- OpenAI: <https://developers.openai.com/api/docs/pricing>.
- Gemini: <https://aistudio.google.com/docs/pricing>.
- DeepSeek: <https://api-docs.deepseek.com/quick_start/pricing>.

**What each 400-question BIRD run would cost.** Estimate, using our v3 baseline token profile:
- per question: 1,268 uncached prompt tokens, about 8,050 cached, 587 completion;
- no thinking tokens; reasoning modes multiply output 3–10×.

| Model | Cache on | Cache off |
|---|---|---|
| Qwen2.5-Coder-7B on L4 (measured, HANDOFF) | $0.60 | — |
| Claude Haiku 5.5 | about $0.21 | about $0.49 |
| gpt-5.4-nano | about $0.46 | about $1.04 |
| DeepSeek flash (off-peak) | about $0.23 | about $0.70 |
| gpt-5.4-mini / Gemini 3.8 Flash | about $1.5–1.7 | about $3.8 |
| Claude Sonnet 5.5 | about $3.9 | about $9.8 |

**Why two API models.**
- **Claude** lets us switch caching on and off *by request*: an API analogue of `baseline_nopc`.
  Its 1.25× write premium makes a sharp prediction: `mask_obs`, which rewrites the prefix, should
  cost *more* on Claude than on vLLM, where a miss costs only recompute.
- **DeepSeek or OpenAI** have automatic caching with a 90–98% discount, the "free cache" regime.

These test whether our $-per-question cost model (C6) predicts the API bill from token counts alone.

**Portability limits to state in the paper.** Our harness speaks the OpenAI chat API to vLLM.
- **Claude** needs a small `rr/llm_anthropic.py` using the official `anthropic` SDK.
  - No assistant prefill on current Claude models (400 error).
  - Requests that send `temperature` are rejected from API version 2026-10-21, so **there is no
    greedy decoding and runs need repeats**.
  - No token logprobs.
  - So **`no_thoughts` (prefill-based) and UGT (prefill + logprobs) do not port**. Only baseline,
    memory, masking and error hints do. `no_thoughts` could be approximated by an instruction plus
    a low effort setting, but that is a different mechanism.
- **OpenAI and DeepSeek** have no `continue_final_message` either. Check logprob support per model
  before promising UGT there.
- `--record-llm` / `--replay-llm` already exist. Record every API call so that reruns of the
  analysis cost nothing.

### 2.4 Reasoning models: testing the thinking-time methods where they matter most

Our thinking-time results are for a non-reasoning 7B: −83% LLM time with `no_thoughts` plus verified
memory, and +13 points with UGT. With a reasoning model, thinking tokens dominate output:
- Qwen3 thinking often runs 500–2,000+ tokens per step;
- a Qwen3/3.5 study needed a 32K cap because models often fail to close their reasoning
  (<https://arxiv.org/pdf/2611.10845>, via search snippet; verify).

So the absolute savings should be much larger. The risk is that memory does not shorten thinking at
all.

**Design: Qwen3-8B-FP8 on the L4, same weights, five arms.**

| Arm | Thinking | Reuse | Purpose |
|---|---|---|---|
| T0 | off (`enable_thinking=false`) | none | the "instruct" baseline; comparable to Qwen2.5-Coder-7B |
| T1 | on | none | reasoning baseline: how much of cost is thinking, by step role |
| T2 | on | verified memory (`db_memory_v5` + trust) | **does reused knowledge shorten thinking?** (thinking tokens per step vs question position) |
| T3 | on, capped | verified memory | `thinking_token_budget` (vLLM reasoning config, <https://docs.vllm.ai/en/latest/features/reasoning_outputs/>) at 256 / 1,024; or a fixed cap per step role |
| T4 | **gated** | verified memory | **uncertainty-gated thinking**, natural here: probe the action with thinking off (first-token logprob, as UGT does now); turn on `enable_thinking` for that step only when uncertain. This is UGT where "think" means real reasoning tokens. |

**Measurements.**
- Split `completion_tokens` into reasoning and content tokens. Read `reasoning_content` from the
  vLLM response (needs `--reasoning-parser qwen3`) and count its tokens. Today `rr/llm.py` reads only
  `content` and `usage`, so this is about 10 lines.
- Report reasoning tokens per step role (from `characterize.py`), per question position, and per
  database.
- Report the accuracy–cost Pareto across T0–T4, the "reasoning elasticity" (Set 1 item D) on a
  model where the knob is native.

**Harness changes and risks.**
- `--max-tokens` is 768 today. Thinking needs about 4–8K, or the cap.
- The ReAct stop string `Observation:` could fire *inside* a thinking block. Verify on the pilot
  that vLLM applies stop strings only after the reasoning section ends; otherwise strip thinking
  before stop matching or use the tool-calling API.
- Prefill with thinking on: `continue_final_message` after an assistant prefix, combined with the
  Qwen3 thinking template, may skip or duplicate the `<think>` block. Test T4's probe (thinking off)
  and real call (thinking on) separately. The probe and the real call no longer share a prefix, so
  the prefix-cache saving that UGT relies on is smaller. Measure it.
- Sampling: Qwen recommends temperature 0.6 for thinking. Greedy decoding with thinking can loop.
  Keep temperature 0 for comparability, and report the loop rate (`loop_stop` already exists). Add
  one run at the recommended sampling as a check.
- Optional second reasoning family: DeepSeek-R1-Distill-Qwen-14B-AWQ (always thinks; T1/T2 only),
  to show it is not a Qwen3-template artifact.

**Cost.** Estimate, to be replaced by a 30-question pilot. With thinking, output tokens per question
go up about 5–10×. At L4 throughput, T1 on 200 held-out BIRD questions is about 2–3 h; T2–T4 are
cheaper if the mechanisms work. All five arms on 200 BIRD and 180 LiveSQL questions come to about
10–14 L4-h, which is **$4–6 at spot** or $7–10 on-demand.

---

## 3. Minimal generality matrix

**Configs (4).** C1 is `baseline`. C2 is verified memory with n-gram decoding (`v5_mem_ngram`). C3 is
`v5_nothink_mem_ngram`. C4 is `v5_ugt_ngram`, recalibrated on each model and benchmark's design split
with `calibrate_ugt.py`.

**Models.** M1 Qwen2.5-Coder-7B (L4), M2 Qwen3-8B-FP8 with thinking off (L4), M3
Qwen2.5-Coder-32B bf16 (G4 spot). The reasoning arms T1–T4 of section 2.4 come on top.

**Benchmarks.** B1 BIRD (398 questions), B2 LiveSQLBench-Lite-SQLite Query tasks (180).

**Calibration from `results/v5/run_v5.log`** (398 questions, 7B, L4, 8 workers, each including vLLM
start-up):
- baseline 53.7 min;
- mem_ngram 13.8 min;
- nothink_mem_ngram 10.3 min;
- ugt_ngram 16.0 min, plus a 7.3 min UGT probe.

That is **about 1.7 L4-h per model × benchmark cell (4 configs)**, $1.20 on-demand.

| Cell | Hardware | Hours (estimate) | $ on-demand | $ spot |
|---|---|---|---|---|
| M1 × B1 | — | done | 0 | 0 |
| M1 × B2 | L4 | 1.2 | 0.85 | 0.50 |
| M2 × B1 (thinking off) | L4 | 1.9 | 1.35 | 0.80 |
| M2 × B2 | L4 | 1.3 | 0.90 | 0.55 |
| M2 reasoning arms T1–T4 (200 BIRD + 180 LiveSQL) | L4 | 10–14 | 7–10 | 4–6 |
| M3 × B1 | G4 | 1.7–2.5 | 8–11 | 3–4.5 |
| M3 × B2 | G4 | 1.2–1.8 | 5.5–8 | 2–3 |
| Repeats: 2 extra question orders for C3/C4 on M2 and M3 | L4 + G4 | about 4 | about 8 | about 3.5 |
| API: Claude Haiku 5.5 and DeepSeek flash, C1/C2 × cache on/off, 200 questions per benchmark | — | — | about 3–8 (×3 if thinking or effort is on) | — |
| **Total** | about 18–23 L4-h + about 4–6 G4-h | | **about $35–50** | **about $18–28** |

**Ordering.** Do it in this order, so that each step's result decides whether the next one is
worth it:
1. LiveSQL adapter, then M1 × B2.
2. M2 pilot, thinking on vs off.
3. M2 matrix and reasoning arms.
4. M3.
5. API.

**Statistics.** Use the same statistics as the paper on every cell: paired and database-cluster
bootstrap, Holm correction, and TOST at ±3 points. On B2 the TOST will often be inconclusive
(n = 135 held-out). Say so rather than claim equivalence.

---

## 4. Quick wins within the current budget

### Free (no GPU)

1. **Annotation-robustness re-score on BIRD's corrected dev set.**
   - Data: `birdsql/bird_sql_dev_20251106`
     (<https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106>), 1,534 questions, same ids.
   - I compared it with `bird_meta/subset.json`: **211 of the 300 held-out questions have identical
     question and evidence text, and 32 of those 211 have changed gold SQL.** The remaining 89
     held-out questions were reworded, so old predictions do not apply to them.
   - Re-score every existing run's predictions on the 211 against the corrected gold, after a
     DuckDB parity check of the new gold.
   - Check that the headline deltas keep their sign. This answers the "BIRD gold is noisy" critique;
     audits claim large error rates in the original gold, e.g.
     <https://arxiv.org/pdf/2610.05540>.
2. **API re-pricing of existing traces.** Every step already logs prompt, cached and completion
   tokens.
   - Price every v4/v5 config under the section 2.3 sheet, with Claude's write premium charged on
     each step's uncached-but-cacheable tokens.
   - Show which mechanisms change rank. Prediction: `mask_obs` gets worse on Claude, and memory
     injected as a prefix gets better.
   - About half a day in `scripts/analysis/`. Label it "same traces, re-priced"; section 2.3's small
     real API run validates it.
3. **Spider 2.0-Lite local adapter and LiveSQL adapter** (sections 1.1 and 1.3). These are code and
   data only; the GPU comes later. Send the LiveSQLBench gold email now. It is automatic, but a human
   must send it.
4. **Use spot L4s:** $0.42/h vs $0.71/h in us-central1. `run_job.sh` already resumes finished
   questions after a preemption. That is 40% off everything below.

### A $2–5 L4 session (about 4–6 h spot)

5. **Qwen3-8B pilot.** 30 design-split questions × {T0, T1}, to measure thinking tokens per step and
   check stop strings and parser behaviour. Then T0/T1/T2 on 200 held-out questions. That is about
   3–4 h and gives the first reasoning-model data point.
6. **LiveSQLBench M1 × B2.** The 4 configs are about 1.2 h, which gives the first non-BIRD result.
7. **Spider 2.0-Lite local, M1 × {C1, C3}.** About 0.5 h. Cheap insurance for the "did you try
   Spider 2.0" question.

### Under $1 of API

8. **Claude Haiku 5.5 on 60 design-split BIRD questions**, C1 with cache on vs off, plus C2. This
   checks the cost model's cache term against a real bill. It needs `rr/llm_anthropic.py` with the
   official SDK; the API key comes from the team.

---

## 5. Open questions and risks

- **LiveSQLBench floor.** If the 7B is below about 8% on B2, accuracy comparisons are uninformative.
  Then use M2 or M3 as the primary model on B2 and keep M1 for cost only.
- **Parity exclusions on LiveSQL** after DuckDB conversion are unknown until step 4. If they are
  above 20%, run B2 on `--engine sqlite`.
- **Qwen3 thinking and the ReAct text protocol.** Stop strings inside thinking, and prefill
  interacting with the think template, could force a switch to the tool-calling API for M2. That
  would be a harness change and must be reported.
- **G4 spot availability** is unknown. L4 capacity was scarce in late November (HANDOFF). Have the
  A100-80GB spot ($3.04/h us-central1, $1.84/h us-east5) as a fallback.
- **Benchmark numbers reached through secondary sources** must be checked against the primary paper
  before citing: the LiveSQLBench leaderboard values, the HarnessSQL numbers, and the reasoning-model
  cap study. This follows the research plan's caveat on cited work.
