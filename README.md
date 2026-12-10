# Reasoning Reuse as View Maintenance: Verified, Maintained, and Shared Memory for Efficient Text-to-SQL Agents

Code, run lists, per-question results and analysis for our CS 839 (Fall 2026, UW–Madison) final project
by Srimathi Ravisankar and Soumyadeep Datta.

**Report:** [`docs/final_report/report.pdf`](docs/final_report/report.pdf) (source `docs/final_report/report.html`,
figures from `docs/final_report/make_figs.py`, run from inside `docs/final_report`).

## What this repository studies

An LLM text-to-SQL agent answers a question through a loop of tool calls (list tables, describe a table, run SQL,
submit). On BIRD, query execution is 0.13% of the agent's combined LLM and database time; the cost is the LLM generating text, and much of
that text repeats work done earlier in the same question, by earlier questions on the same database, or by other
agents running at the same time. The harness here measures that cost and tests mechanisms that avoid or reuse it.
Reused knowledge is handled like a materialized view: verified against the data before it is stored, tracked by its
dependencies, maintained when the data changes, and shared between agents under snapshot isolation.

## Main results

Qwen2.5-Coder-7B-Instruct, vLLM 0.31.0, one NVIDIA L4, greedy decoding, BIRD dev converted to DuckDB.
Details, confidence intervals and limitations are in the report.

| Result | Number | Source |
|---|---|---|
| No thoughts + verified memory + n-gram decoding vs. plain agent, 400 fresh questions, 3 orders, pre-registered | LLM time −82.3% (35.8 → 6.3 s/question); accuracy +7.8 points [3.8, 11.7] | `results/v7/v7_report_all_orders.md` |
| Same agent + submit gate + learned stopping (one order) | 5.53 s/question, 52.0% | `results/v11/RESULTS.md` |
| Refresh vs. no memory under 96 schema/data changes (agent with thoughts) | 8.5 s/question saved [5.0, 12.2] | `results/v4/compare_evolving.md` |
| Planted false facts admitted to the shared board (off / basic check / strict key-join check) | 45 / 8 / 1 of 45 | `results/s6/` |
| Shared verified board vs. no memory, 64 agents, 628 unused questions | +79% throughput, +9.1 points | `results/final_load_test/RESULTS.md` |
| Work stealing vs. per-database barrier, 64 agents | 3.4× throughput | `results/v8/scheduler/sched.md` |
| Snapshot (MVCC) memory vs. shared board under concurrent changes | 0 vs. 186 stale reads | `results/v8/RESULTS_SO_FAR.md`, `results/v8/txn/*/run_summary.json` |

## Repository layout

```
rr/                      the agent harness and all mechanisms
  agent.py               ReAct loop with per-step logging (tokens, cached tokens, LLM time, DB time, errors)
  tools.py, db.py        list_tables / describe_table / run_sql / submit; DuckDB and SQLite backends with timeouts
  llm.py                 OpenAI-compatible client for vLLM (stdlib only); mock.py: scripted fake LLM for tests
  mechanisms.py          scope 1-2 mechanisms (loop_stop, short_thoughts, db_memory, dedup_actions, mask_obs, ...)
  reasoning_mechs.py     thought mechanisms (no_thoughts, adaptive_thoughts, ...)
  submit_mechs.py        submit_gate, ugt / ugt_probe, typed_thoughts, trust_memory, submit_draft
  learned_stop.py        learned stopping rule (49 features, two logistic heads, Poisson cost head)
  memory_v5.py           verified memory (key-join check, value checks)
  maintained_memory*.py  dependency-tracked memory with flush / invalidate / refresh policies
  shared_board.py        shared fact board for concurrent agents (admission check off / basic / strict, false-fact injection)
  txn_memory.py          transactional memory: versioned database and memory, snapshot isolation, restart / re-verify
  sched/                 scheduler benchmark (barrier, work stealing, request ordering)
  controller.py          learned cost-aware controller; reasoning_graph.py, spec_reasoning.py: negative-result mechanisms
  baselines.py           semantic answer cache and AWM-style workflow memory baselines
scripts/                 data preparation, runners, scoring, analysis
  prepare_bird.py, check_parity.py, make_subset.py     BIRD -> DuckDB, gold parity check, question splits
  run_agent.py                                         run one single-agent condition
  run_concurrent.py, run_concurrent_txn.py             concurrent agents with shared / transactional memory
  run_sched_bench.py                                   scheduling benchmark
  make_change_stream.py, make_concurrent_change_stream.py   schema and data change workloads
  calibrate_ugt.py, train_stop_policy.py, train_controller.py   thresholds and policies (design split only)
  score.py, compare_runs.py                            execution accuracy, paired bootstrap comparisons
  analysis/                                            cost model, Pareto, statistics, warehouse model, failure taxonomy
chtc/                    job scripts and one run list per experiment (runs_*.txt)
bird_meta/               question splits, excluded questions, change streams (subset.json includes BIRD questions, evidence and gold SQL, CC BY-SA 4.0; the databases are not included)
results/                 per-question results (scored.jsonl.gz), configs and summaries for every experiment
docs/                    final report, design notes (docs/design/), pre-registration, literature survey
tests/                   CPU-only tests and smoke tests (tests/run_ci.py)
```

## Setup

Python 3.12+ with `duckdb` and `matplotlib` (`sqlglot` is optional and only transpiles gold SQL that fails on
DuckDB). Exact versions are in `requirements.lock`. Retraining the stopping and controller models
(`scripts/train_stop_policy.py`, `scripts/train_controller.py`) also needs `pandas` and `scikit-learn`.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.lock      # Windows: .venv\Scripts\pip

# 1. BIRD dev (dev.zip from bird-bench.github.io) -> DuckDB (types from SQLite typeof(); see bird_meta/MANIFEST.md)
python scripts/prepare_bird.py --bird-dir BIRD/dev --out-dir data
# 2. Gold SQL parity between SQLite and DuckDB, with cached gold results (1,426 of 1,534 questions pass)
python scripts/check_parity.py --tasks data/tasks.json --sqlite-dir BIRD/dev/dev_databases \
    --target-dir data/duckdb --out data/parity.json
# 3. Splits: bird_meta/subset.json (98 design + 300 held-out), bird_meta/fresh_v7.json (400, pre-registered),
#    bird_meta/fresh_load.json (628, load test)
```

Build the `.duckdb` files with the same DuckDB version that reads them; the storage format is version dependent.
The first run of `prepare_bird.py` downloads DuckDB's SQLite extension, so it needs internet access.

Smoke test without a GPU or BIRD (SQLite and the mock LLM):

```bash
python tests/make_toy_bird.py /tmp/toy
python scripts/run_agent.py --tasks /tmp/toy/dev.json --db-dir /tmp/toy/dev_databases \
    --engine sqlite --llm mock --mechanisms db_memory --out /tmp/runs/mem
python tests/run_ci.py            # CPU-only checks of mechanisms, memory, board and transactions
```

## Running the agent

Serve the model, then run a condition. The best configuration from the report:

```bash
vllm serve Qwen/Qwen2.5-Coder-7B-Instruct --enable-prefix-caching --enable-prompt-tokens-details --seed 0 \
    --generation-config vllm --max-model-len 32768 \
    --speculative-config '{"method":"ngram","num_speculative_tokens":5,"prompt_lookup_max":5,"prompt_lookup_min":2}'

python scripts/run_agent.py --tasks bird_meta/subset.json --db-dir data/duckdb --use-evidence --workers 8 \
    --mechanisms no_thoughts+loop_stop+db_memory_v5+trust_memory --out runs/nothink_mem_ngram
python scripts/score.py --run runs/nothink_mem_ngram --db-dir data/duckdb --parity data/parity.json

# Plain-agent baseline: restart vllm serve without --speculative-config, then run with no --mechanisms
python scripts/run_agent.py --tasks bird_meta/subset.json --db-dir data/duckdb --use-evidence --workers 8 --out runs/baseline
python scripts/score.py --run runs/baseline --db-dir data/duckdb --parity data/parity.json

python scripts/compare_runs.py runs/baseline runs/nothink_mem_ngram --split heldout
```

Mechanisms combine with `+`. Names used in the report: `no_thoughts`, `short_thoughts`, `loop_stop`,
`db_memory_prefix`, `db_memory_v5`, `trust_memory`, `submit_gate`, `learned_stop`
(`--learned-stop-model results/analysis/learned_stop/model.json`), `ugt` (`--ugt-taus-file`), `controller`,
`maintained_memory_v5` (`--change-stream`, `--maintain-policy {none,flush,invalidate,refresh}`; `none` is the never-updated policy),
`semantic_cache`, `workflow_memory`, `reasoning_graph`.

`chtc/run_job.sh` runs one line of a run list end to end (start vLLM, check that prefix caching reports cached
tokens, run, score, characterize, pack). `chtc/run_v6.sh` and `scripts/run_all.sh` run a whole list on one GPU machine.

## Reproducing the report

| Report section | Run list(s) | Results |
|---|---|---|
| §6.1 single agent, baselines | `chtc/runs_v5a.txt`, `runs_v5b.txt`, `runs_v6.txt` | `results/v5`, `results/v6` |
| §6.2 pre-registered confirmation | `chtc/runs_v7_fresh.txt`; analysis `scripts/analysis/final/v7_analysis.py` (frozen) | `results/v7` |
| §6.3 add-ons on the best agent | `chtc/runs_v10_on6s.txt`, `runs_v11_best.txt` | `results/v10`, `results/v11` |
| §6.4 memory under data changes | `chtc/runs_v4.txt` (`evo_*`), `runs_v9_evo_nothink.txt` | `results/v4`, `results/v9` |
| §6.5 false facts; sharing under load | `chtc/runs_s6.txt`; `runs_load.txt`, `runs_load_controls.txt`; `runs_v11_concurrent_nothink.txt` | `results/s6`, `results/final_load_test`, `results/v11/concurrent` |
| §6.6 scheduling | `chtc/runs_v8_sched.txt` (`scripts/run_sched_bench.py`) | `results/v8/scheduler` |
| §6.7 transactional memory | `chtc/runs_v8_txn.txt` (6 of its 27 conditions were run), `runs_v11_txn_nothink.txt` (`scripts/run_concurrent_txn.py`; launched by `chtc/v11_chain.sh` with n-gram decoding) | `results/v8/txn`, `results/v11/txn` |
| §6.8 negative results | `chtc/runs_v8_controller.txt`, `runs_v8_graph.txt`, `runs_v8_specreason.txt`; echo and typed thoughts `runs_v5b.txt` | `results/v8`, `results/v8/fast_sql`, `results/v8/sql_pilots`, `results/v5` |
| §6.10 other development runs | `chtc/runs.txt` (v3), `runs_v4.txt`, `runs_v6.txt` | `results/v3`, `results/v4`, `results/v6`, `results/v8/graph` |
| Appendix B, every GPU run | `python docs/final_report/make_run_table.py MIDTERM/midterm_data/meta`, where `MIDTERM` is a checkout of the `midterm-data` branch (it holds the 13 early multi-agent runs) | all of `results/` |
| §3, §6.9 cost profile, $ and warehouse model | none (CPU only): `python scripts/analysis/make_all.py --db-dir data/duckdb`, `python scripts/analysis/warehouse/run.py --db-dir data/duckdb` | `results/analysis` |

## Protocol

- Temperature 0 and seed 0 for every condition. Identical runs still differ on about 27 of 300 answers because
  batched GPU arithmetic is not deterministic, so important configurations were run in three question orders
  (`--order-seed`).
- Mechanisms, thresholds and learned policies are developed on the 98 design questions only. Reported numbers use
  the 300 held-out questions, and the central claim was re-tested once on 400 fresh questions with a pre-registered
  analysis (`docs/preregistration_v7.md`).
- Memory is built only from the agent's own tool results, never from gold SQL or BIRD evidence.
- LLM seconds per question depend on how many requests share the GPU; compare them only at the same `--workers`.
- Accuracy is BIRD execution match on questions whose gold SQL passes the SQLite/DuckDB parity check.

## Known limitations

One model, one benchmark and small databases; several multi-agent and add-on results come from single runs; the
change workloads are synthetic and announce the keys they touch; BIRD's gold queries contain known errors: the
development runs were rescored on BIRD's corrected release (`results/analysis/corrected_gold/`), the fresh-set runs were not. See §7 of the report.
