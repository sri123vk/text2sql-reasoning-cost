# Artifact README: reasoning reuse for a text-to-SQL agent

Artifact-evaluation guide for the `reasonreuse` repository (branch `maintained-memory`).
It maps each claim to the experiment behind it, the command that reproduces it, the
expected output, and the cost. Every table and figure can be regenerated **without a GPU**
from the stored traces in `results/`. Re-executing the agent needs one 24 GB GPU (an L4 in
our runs).

Contents: [1 Overview](#1-overview) · [2 Hardware and software](#2-hardware-and-software) ·
[3 Data and leakage rules](#3-data-and-leakage-rules) · [4 Claims](#4-claims-experiments-commands) ·
[5 Reproduce without a GPU](#5-reproduce-every-table-and-figure-without-a-gpu) ·
[6 Re-run with a GPU](#6-re-run-the-experiments-with-a-gpu) · [7 Exact replay](#7-exact-replay-of-llm-calls) ·
[8 CI benchmark](#8-ci-benchmark-cpu-under-2-minutes) · [9 Caveats](#9-known-caveats)

## 1. Overview

- **Agent.** A plain ReAct agent with the tools `list_tables`, `describe_table`, `run_sql` and
  `submit` (`rr/agent.py`), capped at 15 steps. It runs on BIRD dev converted to DuckDB.
- **Model.** Qwen2.5-Coder-7B-Instruct served by vLLM 0.31.0, at temperature 0 and seed 0.
- **Reuse mechanisms.** They plug into the agent through hooks (`rr/mechanisms.py`,
  `rr/memory_v5.py`, `rr/maintained_memory.py`, `rr/submit_mechs.py`, `rr/reasoning_mechs.py`,
  `rr/shared_board.py`). The agent and the model are never changed.
- **Taxonomy.** `docs/reuse_taxonomy.md` lists every mechanism by scope and by what it reuses.
- **Traces.** Every run stores one JSON record per question with every step: raw reply, parsed
  action, observation, prompt/cached/completion tokens, LLM latency and DB latency. They are
  in `results/<version>/<run>/scored.jsonl.gz`, next to `config.json` (all flags, git
  revision, library versions) and `env.txt` (vLLM version, GPU, decoding config).

| Version | Runs | Code | What |
|---|---|---|---|
| v3 | 15 | `8375c48` | scope 1 and 2 mechanisms, prefix caching on/off, without evidence, combo |
| v4 | 28 | `ae08d6a` | thinking-time mechanisms, n-gram speculative decoding, evolving databases (`evo_*`) |
| v5 | 15 | `51e2202` | verified memory, uncertainty-gated thinking (UGT), echo, repeats with other question orders |
| v6 | 22 + 4 | `416b2f9` | running at the time of writing: repeats, combo ablation, memory-size sweep, semantic-cache/workflow baselines, table-level invalidation, single-worker latency, false-fact injection |

## 2. Hardware and software

| | Used for the reported runs | Needed to reproduce the tables |
|---|---|---|
| GPU | 1x NVIDIA L4 (24 GB), GCP g2-standard-4, driver 615.71.10 | none |
| Serving | vLLM 0.31.0 (`vllm/vllm-openai:v0.31.0` on CHTC) with `--enable-prefix-caching --enable-prompt-tokens-details --generation-config vllm --seed 0`; `SPEC=ngram` adds n-gram speculative decoding | none |
| Python | 3.12 on the VM; 3.13 on Windows for analysis | 3.10+ |
| Packages | `requirements.lock`: duckdb 2.0.0, sqlglot 30.25.0, matplotlib 3.11.2, numpy 2.5.4 | same. The elasticity step also needs `tokenizers` and the Qwen2.5-Coder tokenizer in the HF cache (downloaded once) |
| Data | BIRD dev (`dev.zip`, md5 `04b4af22…`), converted to DuckDB (`bird_meta/MANIFEST.md`) | only for the C4 content check, the value checks of the failure taxonomy, and re-runs |

Use the same DuckDB version that wrote the `.duckdb` files (2.0.0), because the storage format
depends on the version.

Install for analysis: `python -m venv .venv && .venv/bin/pip install -r requirements.lock tokenizers`.

## 3. Data and leakage rules

- **Questions.** `bird_meta/subset.json` holds 398 questions from all 11 databases, stratified
  by difficulty. 98 are in the **design** split, used for tuning and calibration. 300 are in
  the **heldout** split, and every reported number uses them.
- **Parity.** 1,426 of 1,534 gold queries return the same result on SQLite and DuckDB. The
  other 108 are excluded, with reasons, in `bird_meta/excluded.json`.
- **Gold.** Gold result keys are in `bird_meta/parity.json`. A prediction that misses the stored
  key is compared at 6 significant digits, and only when gold on DuckDB reproduces the key
  exactly.
- **Memory sources.** Memory is written only from the agent's own tool results. It never uses
  gold SQL or BIRD evidence. Without evidence, the evidence text is deleted from the task, so
  no mechanism can read it.
- **File access.** Agent SQL cannot read files (`enable_external_access=false`, settings locked).
  Without this, the agent could read `subset.json`.
- **Calibration.** UGT thresholds come from the design split only
  (`results/v5/v5_ugt_probe/taus.json`, `scripts/calibrate_ugt.py`).
- **Disclosed exceptions.**
  - `combo` (v3), `v4_best*` and `v4_no_thoughts_ngram` were defined after seeing results.
  - Some v4 thresholds were motivated by held-out v3 traces.
  - All of this is listed in `results.md`.
- **Evolving databases.**
  - The change stream is `bird_meta/changes_v1.json`: 96 changes (45 row deletes, 30 column
    renames, 21 value recodes).
  - Every affected question has gold that was rewritten and checked by execution.
  - Each run works on a fresh copy of the database, and answers are scored on the version the
    question was asked on.
- **Mock LLM.** `rr/mock.py` reads gold SQL. It exists only to test the pipeline, and its
  numbers are never reported.

## 4. Claims, experiments, commands

"Expected" values are what the stored traces give. Re-running on a GPU gives the same values
up to the noise described in §9.

| # | Claim | Experiment (runs) | Reproduce (no GPU) | Expected |
|---|---|---|---|---|
| C1 | Most of a baseline's work is re-derivation: 91% of exploration facts were already found by an earlier question on the same DB (27% of output tokens); 19% of steps repeat an action exactly; 64% of output tokens are Thought text | v3/v4/v5 baselines | `python scripts/analysis/make_all.py` → `results/analysis/characterization/*.csv`, REPORT §4 | repetition.csv: v5_baseline 91 / 27.3 / 19.3 |
| C2 | Prefix (KV) caching cuts LLM time by 30% with no detectable accuracy change | v3 `baseline`, `baseline_nopc` | gunzip the two runs (§5), then `python scripts/compare_runs.py results/v3/baseline results/v3/baseline_nopc --split heldout` | 38.3 vs 55.1 s/q; uncached prompt tok 1,268 vs 9,696 |
| C3 | Scope-1 mechanisms save time without a detectable accuracy change: short_thoughts −26%, loop_stop −17%; mask_obs breaks the cache; error_hints lowers accuracy | v3 runs | `results/v3/compare_heldout.md` (regenerate as in C2 with all v3 runs) | as in results.md v3 table |
| C4 | Cross-question memory cuts steps and time (−18% text, −50% uncached prompt tokens as a KV prefix), pays for itself by question 1–3 of a database, and adds +7.3 points without evidence | v3 `db_memory*`, `*_noev` | compare_runs as C2; break-even: make_all → `results/analysis/cost/breakeven*.csv`, REPORT §1 | db_memory_noev 34.3% vs 27.0% |
| C5 | Savings stack: combo −52% (v3), with n-gram decoding −66% | v3 `combo`, v4/v5 `*_combo_ngram` | `results/v4/compare_vs_baseline.md`, `results/v5/compare_vs_baseline.md` | 18.4 s (v3), 13.2 s (v5) |
| C6 | Thinking-free agent with verified memory: 6.3 s/q (−83%), $0.22 per 1k questions vs $1.50 | v5 `v5_nothink_mem_ngram` | make_all → `cost/per_run.csv`, `pareto/*` | 50.0%, 6.3 s, 122 output tok/q |
| C7 | Uncertainty-gated thinking + verified memory: +13.0 points, the only accuracy gain that survives Holm correction (98 comparisons) | v5 `v5_ugt_ngram` vs `v5_baseline` | make_all → `stats/comparisons.csv`, REPORT §5 | 55.3% vs 42.3%; Holm p = 0.0016; cluster CI [+5.4, +21.5] |
| C8 | Memory under database changes must be maintained: refresh −8.5 s/q and 0 stale facts; never-updated memory saves nothing, 75% of questions see an invalid fact, and those questions score 25.2% vs 31.9% | v4 `evo_*` | make_all → `evo/*.csv`, REPORT §6 (the content check needs the DuckDB files, otherwise the cached `fact_truth_cache.json` is used) | exposure.csv, stale_exposed_paired.csv |
| C9 | Verification fixes poisoned memory: the unverified join `badges.UserId = users.AccountId` was shown on 35 held-out questions per combo run and every answer that used it was wrong; verified memory shows no join that fails the key-join check | v4 combo family vs v5 `db_memory_v5` runs | `python scripts/analysis/failure_taxonomy.py` → `results/analysis/failure_taxonomy/reuse.csv` | 35 / 6 / 6 (v4_combo); 0 poisoned-join answers in v5 memory runs |
| C10 | Echoing earlier turns hurts and is order-unstable (37.3 / 48.7 / 47.7%). The model copies the echo's trace format, sending two actions per reply, and loop_stop ends the question without an answer | v5 `*_echo*` | failure_taxonomy.py → `counts.csv` (multi_action, no_answer) | see `docs/failure_taxonomy.md` |
| C11 | Negative results: submit_draft, branch_on_error, plan_cache and typed thoughts do not help, and speculating tool calls is worth ≤ 0.1% | v4/v5 | `results.md` v4 review; `scripts/spec_replay.py` | as stated |

## 5. Reproduce every table and figure without a GPU

```bash
# one command for the analysis layer (cost model, Pareto, elasticity, C1 characterization,
# statistics, evolving-DB safety) -> results/analysis/ and REPORT.md; deterministic (fixed seeds)
python scripts/analysis/make_all.py [--db-dir ../bird_duckdb/duckdb]

# failure taxonomy -> results/analysis/failure_taxonomy/ (TAXONOMY.md, counts.csv, flips.csv, ...)
python scripts/analysis/failure_taxonomy.py [--db-dir ../bird_duckdb/duckdb]

# per-run comparison tables (results/v*/compare_*.md); compare_runs.py reads plain scored.jsonl,
# so unpack the runs first (into a scratch copy, to keep results/ unchanged):
mkdir -p /tmp/rr && for r in baseline baseline_nopc short_thoughts loop_stop db_memory db_memory_prefix; do
  mkdir -p /tmp/rr/$r && gzip -dc results/v3/$r/scored.jsonl.gz > /tmp/rr/$r/scored.jsonl; done
python scripts/compare_runs.py /tmp/rr/baseline /tmp/rr/baseline_nopc /tmp/rr/short_thoughts \
    /tmp/rr/loop_stop /tmp/rr/db_memory /tmp/rr/db_memory_prefix --split heldout

# one-file export of all runs (per question) for other tools
python scripts/export_results.py <run roots> --out final_data
```

| Output | Produced by | Inputs |
|---|---|---|
| results.md tables (v3/v4/v5) | `compare_runs.py` | `results/v*/<run>/scored.jsonl.gz` |
| REPORT §1 cost, latency model, break-even (`cost/`) | `make_all.py` (cost_model) | traces + queue logs (`results/v4/*.log`, `results/v5/run_v5.log`) |
| REPORT §2 Pareto (`pareto/*.png`) | `make_all.py` (pareto) | traces |
| REPORT §3 elasticity | `make_all.py` (elasticity) | traces + Qwen tokenizer |
| REPORT §4 characterization (`characterization/roles.png`) | `make_all.py` (characterize_c1) | traces |
| REPORT §5 statistics (Holm/McNemar, TOST, cluster bootstrap, noise floor) | `make_all.py` (stats) | traces |
| REPORT §6 evolving-DB safety | `make_all.py` (evo_safety) | `evo_*` traces, `maintain_log.jsonl`, `bird_meta/changes_v1.json`, DuckDB files (or the cache) |
| Failure taxonomy | `failure_taxonomy.py` | traces, `bird_meta/subset.json`, `bird_meta/changes_v1.json`, DuckDB files (or `value_cache.json`/`join_cache.json`) |

Runtime and cost: CPU only. The analysis reads about 60 runs of 398 questions each. The
first failure-taxonomy run queries the DuckDB files for literal and join checks; later runs
use the caches. The cost is $0.

## 6. Re-run the experiments with a GPU

```bash
# 0. data (once): BIRD dev -> DuckDB, gold parity, subset
python scripts/prepare_bird.py --bird-dir BIRD/dev --out-dir data
python scripts/check_parity.py --tasks data/tasks.json --sqlite-dir BIRD/dev/dev_databases \
    --target-dir data/duckdb --out data/parity.json
python scripts/make_subset.py --tasks data/tasks.json --parity data/parity.json --n 400 --out data/subset.json
bash chtc/pack.sh data            # -> chtc/reasonreuse.tar.gz (code at HEAD) + chtc/bird_duckdb.tar.gz

# 1a. any single-GPU Linux machine with vLLM 0.31.0 (unpack both tarballs side by side)
HF_HOME=/persistent/hf RUNS_DIR=runs_v5 bash reasonreuse/scripts/run_all.sh reasonreuse/chtc/runs_v5b.txt
#     one condition: SPEC=ngram PREFIX_CACHE=1 bash reasonreuse/chtc/run_job.sh <name> <mech+mech> yes [agent args]
#     v5 as run (calibration on design, then main runs): bash reasonreuse/chtc/run_v5.sh
#     v6: bash reasonreuse/chtc/run_v6.sh
# 1b. CHTC: cp chtc/bird_duckdb.tar.gz /staging/NETID/; mkdir -p chtc/logs; cd chtc; condor_submit run.sub
```

| Run list | Conditions | GPU time (one L4) | Cost at $0.71/h |
|---|---|---|---|
| `chtc/runs.txt` (v3) | 14 | ~11 h (2026-10-31 20:21 → 11-01 07:23) | ~$8 |
| `chtc/runs_v4.txt` (+ post-hoc `v4_best*`) | 28 | ~21.5 h (2026-11-29 20:35 → 11-30 18:05) | ~$15 |
| `chtc/runs_v5a.txt` + `runs_v5b.txt` | 1 + 14 | ~6.2 h (2026-11-30 18:05 → 12-01 00:19) | ~$4.5 |
| `chtc/runs_v6.txt` + `runs_s6.txt` | 22 + 4 | ~9–10 h (estimate) | ~$7 |

A single condition takes about 55 min (baseline) or 13–20 min (n-gram configurations) for 398
questions, including ~3 min of vLLM start-up (queue-log intervals, `results/v5/run_v5.log`). Each job checks that `cached_tokens` is reported
(> 0 with prefix caching on, 0 with it off), then runs, scores, characterizes and packs.
Per-run outputs: `trajectories.jsonl`, `scored.jsonl`, `config.json`, `env.txt`,
`characterization/`, `memory/`, and `maintain_log.jsonl` for evolving runs. Compress
`scored.jsonl` to `.gz` and copy the folder into `results/<version>/` to include it in the
analysis.

## 7. Exact replay of LLM calls

`rr/replay.py` records every LLM request and its full response (`RecordingLLM` writes
`<out>/llm_calls.jsonl`, keyed by a SHA-256 of the messages and call arguments).
`ReplayLLM` serves them back, so a recorded run can be re-executed with no GPU, end to end:
parser, tools, memory, mechanisms and scoring. A request that was not recorded raises
`ReplayMiss` and shows the first differing message. This catches code changes that alter a
prompt.

- **Stored runs cannot be replayed.** The runs in `results/` predate the recorder. Their traces
  keep each reply and its token counts, but not the exact prompt of each call: the memory block
  as it stood, and the message list after mechanisms transform it. So they can be re-scored and
  re-analysed, but not re-executed.
- **Recording from now on.** `scripts/run_agent.py` needs two flags. It is not changed yet; the
  lines to add are below.
- **Database threads.** Record and replay with `--db-threads 1`. Multi-threaded DuckDB returns
  unordered rows in a varying order, which changes the next prompt.

```python
# in parse_args():
p.add_argument("--record-llm", action="store_true", help="write every LLM call to <out>/llm_calls.jsonl")
p.add_argument("--replay-llm", default=None, help="serve LLM calls from this llm_calls.jsonl (no server)")
# in main(), right after `llm` is created (after the mock/openai if/else):
from rr.replay import wrap as wrap_llm; llm = wrap_llm(llm, args, args.out)
```

```bash
python scripts/run_agent.py ... --db-threads 1 --record-llm --out runs/x             # on the GPU machine
python scripts/run_agent.py ... --db-threads 1 --replay-llm runs/x/llm_calls.jsonl --out runs/x_replay   # anywhere
```

`tests/test_replay.py` records three mock conditions on the toy data and replays them. The
conditions are the baseline, combo, and memory_v5 + UGT with echo; the last makes probe calls
with `top_logprobs`. The test asserts identical trajectories.

Recorded files hold every call's full prompt:
- size: about 4 bytes per prompt token summed over the question's calls, i.e. roughly 40 KB
  per question for the baseline (9.3k prompt tokens per question) and 15–20 MB per 398-question
  run;
- compression: they compress well with gzip, because consecutive calls share their prefix.

## 8. CI benchmark (CPU, under 2 minutes)

```bash
python tests/run_ci.py            # or: --keep DIR to inspect the outputs
```

The benchmark does five things:
1. Builds the toy BIRD data (2 databases, 12 questions) and converts it to DuckDB.
2. Runs every `tests/test_*.py`.
3. Runs and scores four mock conditions:
   - `none`;
   - `combo`;
   - `db_memory_v5` + UGT;
   - `maintained_memory` under a 2-change stream (rename and recode), with policies none and
     refresh.
4. Checks the outputs:
   - record counts, statuses and 12/12 accuracy for the static conditions;
   - memory injection, UGT probes and the maintenance log;
   - stale vs refreshed facts in the prompt;
   - online scoring against the rewritten gold.
5. Runs `characterize.py` and `failure_taxonomy.py` on the toy runs.

The GitHub Actions workflow is kept at `docs/ci_workflow.yml.example`. To run it on every
push, copy it to `.github/workflows/ci.yml`; it uses Python 3.12 and `duckdb` and `sqlglot`
from `requirements.lock`. The mock LLM reads gold SQL, so these numbers only show that the
pipeline works.

## 9. Known caveats

- **Single runs.**
  - Most conditions ran once. Repeats with other question orders exist for the baseline
    (×3), combo_ngram (×2) and ugt_echo_ngram (×3).
  - Baseline accuracy varies by up to 3 points across orders. An unstable memory variant
    varies by up to 11.
  - Single-run differences below about 4 points are noise.
  - The headline configurations `v5_ugt_ngram` and `v5_nothink_mem_ngram` ran once; v6
    repeats them.
- **"No detectable change" is not "unchanged".**
  - TOST at ±3 points establishes equivalence for only 3 of 98 comparisons.
  - Memory makes the questions within a database dependent, so use the database-cluster
    bootstrap CIs.
- **Latency depends on batch load.**
  - LLM seconds come from 8 databases sharing one GPU.
  - The n-gram speedup is 1.74× at batch 1 and 1.41× at batch 8.
  - Output tokens are the batch-independent measure.
  - `v4_no_thoughts` has one runaway query: its makespan is inflated, so use its LLM-time
    columns.
- **Determinism.**
  - Greedy decoding at temperature 0 is still not bit-reproducible under batching: the same
    question can decode differently when other requests share the batch.
  - DuckDB row order without ORDER BY varies with threads.
  - A GPU re-run therefore reproduces aggregate numbers within the noise floor, not identical
    traces. Only replay (§7) is exact.
- **Decoding config.** Runs before v3 used Qwen's `generation_config.json`
  (repetition_penalty 1.1). Every reported run uses `--generation-config vllm` (plain greedy),
  recorded in `env.txt`.
- **Heuristic labels.** These are heuristics, and the failure taxonomy's labels are
  structural proxies (`docs/failure_taxonomy.md`):
  - step roles;
  - fact keys;
  - near-duplicate detection;
  - join parsing;
  - the cross-agent simulation.
- **Post-hoc conditions.** These are reported as such in `results.md`:
  - combo (v3);
  - v4_best;
  - the elasticity and break-even pairs.
- **Prices are assumptions.** GPU $0.71/h (L4 on demand); API $1 / $4 per 1M input/output
  tokens with cached input at 10%. Only ratios between configurations carry over.
- **Unavailable items.** Suffix decoding (arctic-inference) does not install on vLLM 0.31 /
  torch 2.13 and was dropped. Prompt-logprob requests bypass vLLM's prefix cache, so the
  submit_draft result is specific to this serving stack.
- **GPU VM gotcha.** A kernel update can break the NVIDIA DKMS module. The fix is
  `sudo apt-get install linux-headers-$(uname -r) && sudo dkms autoinstall -k $(uname -r)`
  (see HANDOFF.md).
