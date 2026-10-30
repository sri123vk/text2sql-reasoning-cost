# reasonreuse: where does a text-to-SQL agent's reasoning go, and how much can be reused?

CS 839 project (Soumyadeep Datta, Srimathi Ravisankar). Harness, mechanisms and
analysis for studying LLM-agent reasoning cost on BIRD, with DuckDB as the engine.

## Problem

A data agent answers one question with many LLM calls: it lists tables,
describes them, probes values, drafts queries, recovers from errors and
validates. Each call re-reads a growing context and produces new reasoning.
Much of that work repeats, both inside one question and across questions on
the same database. This project measures that reasoning cost and tests
mechanisms that reuse it, without changing the agent or the model.

## Research questions and hypotheses

- **RQ1 (characterization).** Where do steps, tokens and LLM time go, by step
  role? How much of the prompt is re-read context? How much exploration
  re-derives facts that earlier questions on the same database already found?
  - H1: exploration (schema lookups and value probes) plus error recovery is
    a large share of steps, and the cross-question redundant share grows with
    the number of questions already answered on that database.
- **RQ2 (scope 1, within a question).** Prefix caching, observation masking
  and error hints cut LLM cost per question without lowering accuracy.
  - H2: prefix caching cuts uncached prefill the most; masking trades
    prompt tokens against cache hits; error hints cut recovery steps.
- **RQ3 (scope 2, across questions).** A per-database memory written from the
  agent's own tool results cuts steps and tokens on later questions.
  - H3: memory removes most redundant exploration, keeps accuracy within
    noise of the baseline, and its benefit grows with question position.
- **Scope 3 (across concurrent agents)** comes after the midpoint.

## Layout

```
rr/agent.py        ReAct loop with per-step logging (tokens, cached tokens, LLM time, DB time, errors)
rr/tools.py        list_tables, describe_table, run_sql, submit
rr/mechanisms.py   mask_obs, error_hints (scope 1); db_memory (scope 2); schema_upfront (reference)
rr/db.py           DuckDB and SQLite backends with timeouts
rr/llm.py          OpenAI-compatible client (vLLM), stdlib only
rr/mock.py         scripted fake LLM, for pipeline tests only
scripts/prepare_bird.py   BIRD SQLite -> DuckDB, task file
scripts/check_parity.py   gold SQL on SQLite vs DuckDB; caches gold result keys
scripts/make_subset.py    stratified subset with design / heldout split
scripts/run_agent.py      run one condition
scripts/score.py          execution accuracy (BIRD set equality)
scripts/characterize.py   RQ1 analysis + plots
scripts/compare_runs.py   conditions vs baseline, paired bootstrap CIs
chtc/                     HTCondor submit file, job script, run list
tests/make_toy_bird.py    tiny BIRD-format dataset for smoke tests
```

## Setup

Requirements: Python 3.10+, `duckdb`, `matplotlib`; optional `sqlglot` (used
only to transpile gold SQL that fails on DuckDB). The agent client needs no
extra packages.

```bash
pip install duckdb matplotlib sqlglot

# 1. BIRD dev (original dev.zip from bird-bench.github.io) -> DuckDB. Default --method stored_type:
#    per-column types from SQLite typeof(), dates kept as text (see bird_meta/MANIFEST.md)
python scripts/prepare_bird.py --bird-dir BIRD/dev --out-dir data
# 2. Gold SQL parity and cached gold results
python scripts/check_parity.py --tasks data/tasks.json --sqlite-dir BIRD/dev/dev_databases \
    --target-dir data/duckdb --out data/parity.json
# 3. Subset (all 11 databases, stratified by difficulty)
python scripts/make_subset.py --tasks data/tasks.json --parity data/parity.json --n 400 --out data/subset.json
```

Smoke test without a GPU or BIRD (uses SQLite and the mock LLM):

```bash
python tests/make_toy_bird.py /tmp/toy
python scripts/run_agent.py --tasks /tmp/toy/dev.json --db-dir /tmp/toy/dev_databases \
    --engine sqlite --llm mock --mechanisms db_memory --out /tmp/runs/mem
python scripts/characterize.py --run /tmp/runs/mem --plots
```

On Windows (tested with Python 3.13, duckdb 2.0.0; versions in `requirements.lock`):

```bash
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
# use a real folder instead of /tmp, e.g. C:/scratch/toy; forward slashes work
.venv\Scripts\python tests/make_toy_bird.py C:/scratch/toy
.venv\Scripts\python scripts/prepare_bird.py --bird-dir C:/scratch/toy --out-dir C:/scratch/toydata
```

Build the `.duckdb` files with the same DuckDB version that reads them on
CHTC; the storage format is version dependent.

## Running a condition

Serve the model with vLLM, then run the harness:

```bash
vllm serve Qwen/Qwen2.5-Coder-7B-Instruct --enable-prefix-caching --enable-prompt-tokens-details --seed 0
python scripts/run_agent.py --tasks data/subset.json --db-dir data/duckdb \
    --mechanisms none --use-evidence --out runs/baseline
python scripts/score.py --run runs/baseline --db-dir data/duckdb --parity data/parity.json
python scripts/characterize.py --run runs/baseline --plots
python scripts/compare_runs.py runs/baseline runs/db_memory runs/error_hints --split heldout
```

`bash chtc/pack.sh ../data_st` builds the two job inputs in `chtc/`:
`reasonreuse.tar.gz` (committed code at HEAD) and `bird_duckdb.tar.gz`
(`bird/duckdb`, `bird/subset.json`, `bird/parity.json`). `chtc/runs.txt` holds
one condition per line. Each job (`chtc/run_job.sh`) starts vLLM (image pinned
to v0.31.0), checks that `cached_tokens` is reported and is > 0 with prefix
caching on and 0 with it off, then runs, scores, characterizes and packs, even
when some questions hit harness errors.

- CHTC: copy `bird_duckdb.tar.gz` to `/staging/NETID`, `mkdir -p chtc/logs`,
  then `condor_submit run.sub` from `chtc/`.
- Any single GPU machine with vLLM: unpack both tarballs side by side and run
  `HF_HOME=/persistent/hf bash reasonreuse/scripts/run_all.sh` (all conditions
  in order; on 2xT4 add `VLLM_EXTRA="--tensor-parallel-size 2 --dtype float16"`,
  which changes the dtype, so do not mix those runs with bf16 runs).

## Conditions

| Run | What changes | Scope |
|---|---|---|
| baseline | plain ReAct, vLLM prefix caching on | - |
| baseline_nopc | prefix caching off | 1 (KV reuse) |
| mask_obs | older observations masked past a context size | 1 (context) |
| error_hints | DB errors come back with did-you-mean + columns | 1 (repair) |
| db_memory | facts from earlier questions on the same DB injected | 2 |
| db_memory_hints | db_memory + error_hints | 1 + 2 |
| schema_upfront | full schema in the prompt (reference: no exploration) | reference |
| *_noev | same without BIRD's evidence hints | - |

## Protocol (keep these fixed)

- Temperature 0, seed 0 for all conditions; repeat the baseline once to
  measure run-to-run variability, and report differences against it.
- Primary cost metrics are load-independent: steps, LLM calls, prompt,
  uncached prompt and completion tokens. Latency depends on how many requests
  share the GPU, so it is reported at a fixed concurrency (`--workers`) and
  treated as secondary.
- Mechanisms are designed and tuned on the `design` split only; reported
  numbers use `heldout`.
- Memory is built only from the agent's own tool results, never from gold
  SQL or BIRD evidence. Question order within a database is BIRD's order;
  `--order-seed` reshuffles it to test order sensitivity.
- Memory runs report their cost: tokens added by injected notes are counted
  in prompt tokens.
- Accuracy uses BIRD execution match on questions whose gold SQL passes the
  SQLite/DuckDB parity check; excluded questions are listed in parity.json.
- Role labels and knowledge keys are regex heuristics (`rr/sqlutil.py`); spot
  check 30 labeled steps by hand before reporting role shares.

## Known limitations

- `db_memory` retrieves facts by word overlap with the question; it can miss
  relevant tables (e.g. a question that never names the table). Retrieval
  quality is a knob to study, not a solved part.
- Masking changes the prompt prefix, so it can lower prefix-cache hits; this
  interaction is measured, not assumed away.
- The mock LLM reads gold SQL. Its numbers only show the pipeline works.
