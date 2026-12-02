# BIRD-Train Trajectory Corpus

*Master agenda project X1 ("BIRD-train data engine"), 2026-12-01. Branch `maintained-memory`. This document describes the pipeline. Nothing in it has been run yet: the download and the runs are meant for the GPU VM, not the laptop.*

Files:
- `scripts/prepare_bird_train.sh`: download, convert, parity check, task files, manifest.
- `scripts/make_train_corpus.py`: task files with the leakage assertion, stratification and the split.
- `chtc/runs_v7_train.txt`: the agent runs that collect the trajectories.

---

## 1. Purpose

Every learned or calibrated component so far was fitted on the 98-question design split of BIRD dev:
- the UGT thresholds (`calibrate_ugt.py`);
- the learned stop policy (`results/analysis/learned_stop`);
- the planned per-step optimizer (OP1).

That split is small, and it shares its 11 databases with the held-out questions. The corpus replaces it with several thousand questions on 69 different databases. It has three uses:

1. **Calibration at a sample size that can certify something** (TT1, theory R3).
   - On the 98 design questions, no learn-then-test threshold certifies the selective disagreement risk even at α = 0.10. The UGT check in `results/analysis/offline_checks/REPORT.md` §3 has the details.
   - At the observed disagreement rate (about 3%), certifying α = 0.05 at δ = 0.05 needs about 260–530 gated probes per action.
   - `train_calib` (about 2.5k questions) gives that: roughly 30% of probes are gated at τ = 0.85, so the pooled non-submit actions yield about 2k gated probes.
2. **Fitting learned components on databases disjoint from evaluation**: the learned stop's continuation value (TT3 / theory R5) and the per-step optimizer's cost and value models (OP1). All of them are fitted on `train_design` and calibrated on `train_calib`.
3. **Self-distillation data** (TT5, TT6, SY1).
   - Recorded LLM calls (`--record-llm`) of the greedy reference.
   - K = 4 sampled trajectories per question on a stratified subset, used for best-of-K filtering: the correct and shortest sample becomes the distillation target.
   - Drafter training data for speculative decoding.

What the corpus is **not** for: any reported accuracy or cost claim. Claims stay on the fresh dev split and on LiveSQLBench (agenda §7, rule 3).

---

## 2. Source

- **BIRD train**, from the official link on https://bird-bench.github.io:
  - URL: `https://bird-bench.oss-cn-beijing.aliyuncs.com/train.zip`
  - 8,919,543,554 bytes (HEAD request, 2026-12-01; Last-Modified 2023-07-11)
  - 9,428 questions on 69 databases (Li et al., arXiv 2305.03111)
- The zip holds:
  - `train/train.json`, with fields `db_id`, `question`, `evidence`, `SQL`. There is no `question_id` and no difficulty label.
  - a nested `train_databases.zip` that unpacks to `<db>/<db>.sqlite`.
- Known issue: about 425 gold queries do not execute (reported by later work). The parity step removes them along with DuckDB mismatches.
- **BIRD dev** `dev.json` is needed only for the leakage check:
  - It comes from `dev.zip`, 346 MB, md5 `04b4af221c9186361f09b16abfd917ec`, the same file as `bird_meta/MANIFEST.md`.
  - The script extracts `dev.json` alone and deletes the zip.
  - Set `DEV_JSON=` to use a copy you already have.

---

## 3. Pipeline (`scripts/prepare_bird_train.sh`)

| step | what | output |
|---|---|---|
| 1 | resumable `curl -C -` download; size check; sha256 recorded | `bird_train_raw/train.zip` |
| 2 | unzip, then the nested `train_databases.zip`; both zips deleted (`KEEP_ZIP=1` keeps the outer one) | `bird_train_raw/train.json`, `bird_train_raw/train_databases/` |
| 3 | `dev.json` (md5-checked `dev.zip`) | `bird_train_raw/dev.json` |
| 4 | `prepare_bird.py --method stored_type` with duckdb 2.0.0. This is the same conversion as dev: per-column types from SQLite `typeof()`, and dates kept as text | `bird_train/duckdb/*.duckdb`, `tasks.json`, `prepare_log.json` |
| 5 | `check_parity.py`: gold SQL on SQLite vs DuckDB, with a SQLGlot transpile retry; 60 s per query | `bird_train/parity_raw.json` |
| 6 | `make_train_corpus.py` (§4) | `subset.json`, `subset_k4.json`, `parity.json`, `corpus_manifest.json` |
| 7 | manifest: checksums, sizes, versions, counts | `bird_train/MANIFEST.txt` |

Every step is skipped when its output exists, so a rerun resumes. `KEEP_SQLITE=0` deletes the SQLite files (about 30 GB) after parity; keep them if parity might need re-running.

`bird_train/` has the same layout as `bird/` for dev: `duckdb/`, `subset.json` and `parity.json`. So `chtc/run_job.sh` and `scripts/score.py` work unchanged with `BIRD_DIR=bird_train`.

---

## 4. Task files and leakage rules (`scripts/make_train_corpus.py`)

### Leakage rules
These are hard: the script exits non-zero, before writing anything, if any rule is violated.
1. **No database overlap.** No train `db_id` may be one of the 11 dev databases (hard-coded) or any `db_id` in the dev file. This is checked on the input and fails immediately; BIRD's split is disjoint by construction, so a failure means the wrong files were passed.
2. **No dev question text.** A train question whose normalized text (lower case, whitespace collapsed, trailing `?.!` removed) equals a dev question is dropped. So is one with the same bag of words as a dev question. Dropped questions are listed in `corpus_manifest.json` (`dropped_leakage`). The written files are then re-checked against both rules, and any hit is fatal.
3. **A complete dev list.** The dev file must hold at least 1,534 questions (`--min-dev-questions`). This stops the text check from passing silently against, for example, the 398-question `bird_meta/subset.json`.
4. **Distinct question ids.** Train ids are `1,000,000 + index in train.json`, so they never collide with dev ids in joined analyses. The original index is kept as `source_index`.

### Stratification
BIRD train has no difficulty labels. Each question gets a complexity bucket from its gold SQL:
- points: joins, subqueries ×2, set operations ×2, GROUP BY / ORDER BY / HAVING, CASE/IIF, window functions ×2;
- buckets: simple ≤ 1, moderate 2–3, challenging ≥ 4.

The bucket is stored in `difficulty`, with `difficulty_source = gold_sql_complexity`. `--n` (default: all) samples the same fraction from every (db_id, bucket) cell, like `make_subset.py`.

### Split
- `train_design` / `train_calib`, about 70/30, **by database** (`--split-by db`, the default).
- Memory carries over between questions on the same database. A question-level split would let calibration questions share memory, and therefore state, with fitting questions, which breaks the exchangeability that conformal calibration assumes.
- Databases are assigned in a seeded, size-stratified way, so both splits get large and small databases.
- `--split-by question` is available if a per-database split is ever needed.

### Other outputs
- **`subset_k4.json`**: a (db_id, bucket)-stratified sample of `--k4-n 1500` `train_design` questions for the sampled runs, in BIRD order within each database.
- **Question order:** BIRD's order within each database, as for dev, so cross-question memory sees a fixed sequence.

The script was tested on a synthetic corpus built from dev with renamed databases and 1% copied question texts:
- the 16 copied questions were dropped and the output check passed;
- a database named `financial` aborted the run;
- a 398-question dev file aborted the run.

---

## 5. Runs (`chtc/runs_v7_train.txt`)

All runs use Qwen2.5-Coder-7B-Instruct on vLLM, n-gram speculative decoding, prefix caching on, evidence on, `--record-llm`, `--workers 8 --db-threads 2` (as v5/v6).

| run | mechanisms | questions | purpose |
|---|---|---|---|
| `v7t_mem_ngram` | `short_thoughts+loop_stop+db_memory_v5+trust_memory` (combo + verified memory) | all (about 8.4k) | greedy reference trajectories; step features for learned stop / OP1; recorded calls |
| `v7t_ugt_probe_calib` | the same `+ugt_probe` (always think, probe logged) | `train_calib` (about 2.5k) | UGT CRC / LTT thresholds: `ugt_crc.py --run runs_v7_train/v7t_ugt_probe_calib --split train_calib --tag v7t` |
| `v7t_mem_ngram_t07_s{1..4}` | as the reference, `--temperature 0.7 --seed s` | `subset_k4.json` (1,500) | K = 4 samples: distillation targets, best-of-K headroom, continuation values |
| (commented) `v7t_nothink_mem_ngram_k4` | `no_thoughts+loop_stop+db_memory_v5+trust_memory` | `subset_k4.json` | terse targets (TT5) |

Notes:
- **Sampling is supported by the harness.** `run_agent.py` has `--temperature` and `--seed`, and `OpenAICompatLLM` sends both with every request. The K samples are four runs with seeds 1–4. Each run uses one seed for all of its requests; prompts differ, so samples differ across steps.
  - vLLM's n-gram speculation uses rejection sampling, so it preserves the sampling distribution.
  - `VLLM_USE_FLASHINFER_SAMPLER=0` (set in `run_job.sh`) makes vLLM use its PyTorch sampler, which is fine at temperature 0.7.
- **The sampled runs swap the task file** with `--tasks bird_train/subset_k4.json`. `run_job.sh` passes `--tasks $BIRD_DIR/subset.json` first, and argparse keeps the last value. This was verified by parsing every line of the runs file with `run_agent.parse_args`.
- **`scripts/calibrate_ugt.py` reads only `split == "design"`.** Use `scripts/analysis/offline_checks/ugt_crc.py --split train_calib` (CRC + LTT), or add a `--split` option to `calibrate_ugt.py` before running the v7 calibration.
- **Not covered by the harness yet** (agenda X1 lists them): hidden states at action tokens, which need an HF replay sidecar over `llm_calls.jsonl`. Per-step features are derived offline from the trajectories, as `results/analysis/learned_stop/step_dataset.csv.gz` was.

---

## 6. Disk, time and cost estimates

Assumptions are marked. All prices are the project's on-demand L4 figure ($0.71/h, g2-standard-4, `scripts/analysis/common.py`); spot is about 0.3–0.4×.

**Disk.**

| item | size |
|---|---|
| `train.zip` | 8.9 GB (measured, HEAD) |
| nested `train_databases.zip` (deleted after unpacking) | about 9 GB (assumption: about the same as the outer zip) |
| SQLite databases | about 30–32 GB (BIRD reports 33.4 GB for all 95 databases; dev is 1.4 GB) |
| DuckDB databases | about 18–20 GB (assumption: dev ratio, 0.84 GB DuckDB / 1.4 GB SQLite = 0.6) |
| peak during step 2 | about 50 GB; after step 4 about 50 GB (SQLite + DuckDB); `KEEP_SQLITE=0` → about 20 GB |
| run outputs | about 0.3–0.6 GB of `llm_calls.jsonl` per 1k questions per run uncompressed; about 4–6 GB for all runs; scored files are small |
| **recommended free disk** | **≥ 100 GB** (the script refuses below 90 GB) |

**CPU time for preparation** (assumption: 8 vCPUs). Total: **about 3–6 h**. This can run on the GPU VM before the GPU queue starts (about $2–4), or on a cheap CPU VM.
- download: 10–40 min, depending on the route from the Beijing OSS bucket;
- unzip: about 15 min;
- conversion: about 1.5–3 h (`stored_type` scans every column; databases are converted sequentially);
- parity: about 1–2 h (9.4k gold queries on two engines, one worker per database, 60 s timeout).

**GPU time.** Measured v5 throughput on one L4, batched with 8 workers:
- `v5_mem_ngram`: 398 questions in 13.8 min including vLLM start-up, about 1.7–2.1 s per question;
- `v5_ugt_probe`: 98 questions in 7.3 min, about 3 s per question.

Train databases have more tables, so the table assumes 1.0–1.7× per question. The corpus is assumed to have about 8.4k parity-passing questions: 9,428 × about 0.95 executable × about 0.93 DuckDB parity, the dev rate.

| run | questions | estimate |
|---|---|---|
| `v7t_mem_ngram` | about 8.4k | 4.7–8 h |
| `v7t_ugt_probe_calib` | about 2.5k | 2–3.5 h |
| `v7t_mem_ngram_t07_s1..4` | 4 × 1.5k | 3.3–6 h |
| **total** | | **about 10–18 L4-hours ≈ $7–13 on demand ($3–5 spot)**, within the agenda's $10–25 for X1 |

**Wall clock.** About 1–1.5 days including preparation. The GPU part fits the existing 15-hour shutdown backstop if the sampled runs go into a second session.

---

## 7. VM commands

From the home folder that holds the code (`reasonreuse/`, built by `chtc/pack.sh` or `git clone`), with `rr-venv` from `scripts/vm_setup.sh`:

```bash
source ~/rr-venv/bin/activate
cd ~
df -h .                                           # >= 100 GB free
# 1. corpus (CPU; resumable)
bash reasonreuse/scripts/prepare_bird_train.sh 2>&1 | tee prepare_bird_train.log
cat bird_train/MANIFEST.txt                       # counts, leakage check, checksums
# 2. trajectories (GPU)
sudo shutdown -c 2>/dev/null; sudo shutdown -h +1080   # backstop: 18 h
BIRD_DIR=bird_train RUNS_DIR=runs_v7_train HF_HOME=~/hf VLLM_USE_FLASHINFER_SAMPLER=0 POWEROFF=1 \
  bash reasonreuse/scripts/run_all.sh reasonreuse/chtc/runs_v7_train.txt 2>&1 | tee runall_v7_train.log
# 3. calibration on train_calib (CPU, after step 2's probe run)
python reasonreuse/scripts/analysis/offline_checks/ugt_crc.py --run runs_v7_train/v7t_ugt_probe_calib \
  --split train_calib --tag v7t
```

Copy back `bird_train/{MANIFEST.txt,corpus_manifest.json,subset.json,subset_k4.json,parity.json}` and `runs_v7_train/results_*.tar.gz`. Do not copy back the databases.

---

## 8. Caveats

- **Contamination.** Qwen2.5-Coder has probably seen BIRD train during pretraining (agenda TT5). This matters for distillation claims, not for calibration on disjoint databases. LiveSQLBench remains the clean check.
- **Shift from train to dev.** Thresholds calibrated on `train_calib` transfer to dev only under exchangeability between the two. The 69 train databases differ from the 11 dev databases in domain and size. A coverage check on the dev design split, or on the fresh dev split, is still needed: train-calibrated τ̂ should be evaluated on dev probes.
- **The complexity bucket is a proxy.** It is not BIRD's difficulty label; stratification by it only balances the SQL shapes.
- **The estimates in §6 are unverified.** They should be replaced by the numbers in `bird_train/MANIFEST.txt` and the run logs after the first session.
