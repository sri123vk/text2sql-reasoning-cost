# Scope 3 and midterm additions: what was added and how to run it

All additions are new files; no existing harness file was changed, so the v3
results stay reproducible at 8375c48.

| File | Purpose |
|---|---|
| `scripts/sql_reuse_analysis.py` | Closes the proposal's SQL-reuse hypothesis with data from existing traces (no GPU) |
| `rr/shared_board.py` | Scope 3 fact board: sharing, publication policy, DuckDB verification, event log |
| `scripts/run_concurrent.py` | Runs N agents on the same database at once (users or best-of-K attempts) |
| `scripts/summarize_concurrent.py` | One table across scope 3 runs (tokens, throughput, accuracy, board stats, vLLM cache metrics) |
| `scripts/run_scope3.sh`, `chtc/runs_scope3.txt` | Runs the scope 3 conditions on one GPU VM, restarting vLLM per condition |

## 1. SQL-reuse check (done, no GPU)

    python scripts/sql_reuse_analysis.py --run results/v3/baseline --split heldout

Held-out baseline (300 questions):
- DB time per query: median 3.2 ms, p90 8.7 ms. LLM time per step: median 5.2 s (about 1,600x).
- DB share of LLM + DB time: 0.13%.
- Parsing a query with sqlglot: median 0.2 ms, i.e. interception is cheap (0.06x the query).
- Upper bound on DB time SQL-level reuse could save: 0.013 s per question, against 38.3 s of LLM time.
- Query relationships (all 398): 47% new, 31% submit re-running the last draft, 11% exact repeats in the
  question, 7% refinements over the same tables, 3% derivation candidates, ~0% repeats across questions.

Reading: the reuse opportunity exists and matching is cheap, but there is almost no database time
to save at BIRD scale, so the cost to cut is the LLM's.

## 2. Two extra scope 1/2 conditions (GPU, ~1 h each, existing harness)

From the folder holding `reasonreuse/` and `bird/` on the VM:

    PREFIX_CACHE=1 RUNS_DIR=runs_v3 bash reasonreuse/chtc/run_job.sh schema_combo schema_upfront+short_thoughts+loop_stop yes
    PREFIX_CACHE=1 RUNS_DIR=runs_v3 bash reasonreuse/chtc/run_job.sh schema_memory schema_upfront+db_memory_prefix yes --memory-kinds values,join,failure
    # optional: same-machine check for the combo comparison
    PREFIX_CACHE=1 RUNS_DIR=runs_v3 bash reasonreuse/chtc/run_job.sh baseline_combo_vm none yes

Then compare against the v3 baseline:

    python reasonreuse/scripts/compare_runs.py runs_v3/baseline runs_v3/schema_upfront runs_v3/schema_combo runs_v3/schema_memory --split heldout

## 3. Scope 3 pilot (GPU, ~10 min per condition at N=8 + vLLM restart)

    HF_HOME=/persistent/hf bash reasonreuse/scripts/run_scope3.sh
    # results: runs_scope3/<condition>/ and the table runs_scope3/summary.md

Default: held-out questions of codebase_community, card_games and formula_1 (109 questions),
users workload, plain agent, evidence on. Conditions (chtc/runs_scope3.txt, in priority order):
none / private / shared at N=8; shared without verification; shared with epoch:5 and immediate
publication; none and shared at N=16 and N=4.

What each condition answers:
- none vs private vs shared (N fixed): does sharing facts across concurrent agents cut steps and
  tokens beyond each agent's own memory?
- shared at N=4/8/16: does the benefit grow with the number of concurrent agents?
- verify on vs off: false-fact rate (board_stats.shadow_false) and its effect on accuracy and steps.
- publish question vs epoch:5 vs immediate: the update-vs-cache trade-off; look at computed prompt
  tokens, cache-hit share and vllm_prefix_hit_rate.

Metrics to lead with: steps, output tokens and computed prompt tokens per question, throughput
(questions per minute, output tokens per second), vLLM prefix-cache hit rate and peak KV usage,
accuracy (EX). With caching on, decoding dominates time, so expect the shared prefix to show up in
throughput and KV usage more than in per-question seconds.

Check after the first condition: `metrics.jsonl` should contain `prefix_cache` and `cache_usage`
series. The metric names differ across vLLM versions; summarize_concurrent.py matches on substrings.

## Getting the new files onto the VM

The VM job uses the code tarball built by `chtc/pack.sh` from the committed git HEAD. Either commit
the new files to the repo and rebuild the tarball, or copy them into `reasonreuse/` on the VM:

    gcloud compute scp rr/shared_board.py VM:reasonreuse/rr/
    gcloud compute scp scripts/run_concurrent.py scripts/summarize_concurrent.py scripts/run_scope3.sh scripts/sql_reuse_analysis.py VM:reasonreuse/scripts/
    gcloud compute scp chtc/runs_scope3.txt VM:reasonreuse/chtc/

Note that `config.json` records the git revision; uncommitted copies show the old revision, so
commit before the runs you report.

## Tested

With the mock LLM on the toy BIRD data (SQLite and DuckDB, 3-8 concurrent agents): all memory
modes, publication policies, verify on/off, the attempts workload and extra mechanisms run end to
end and score. Unit checks: verification rejects a "missing" column that exists in another table,
values not in the column, and joins on missing columns, and keeps true facts. The mock's numbers
mean nothing; only the pipeline was tested. A real-GPU smoke test (one condition, --limit-per-db 5)
is the first thing to run on the VM.
