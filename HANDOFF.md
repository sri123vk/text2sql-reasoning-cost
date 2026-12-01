# Handoff (2026-12-01)

Branch: `maintained-memory` (not yet merged into `master`). Everything below is in this branch.

## Status
- **v4 and v5 are finished.** All runs completed. The GPU VM (`instance-20261030-205415`, us-central1-a) powered itself off at 2026-12-01 00:19 UTC.
- **All results are in the repo:**
  - `results/v4/` holds 28 runs, `results/v5/` holds 15 runs.
  - Each run folder contains `scored.jsonl.gz` (one record per question, with every step) plus `config.json`, `env.txt`, `characterization/` and `memory/`. Database-change runs also have `maintain_log.jsonl`.
  - Queue logs: `results/v4/runall_v4.log`, `results/v4/after_v4.log`, `results/v5/run_v5.log`.
- **Your export format:** `final_data/per_question.csv`, from `python scripts/export_results.py runs_v4 runs_v5 --out final_data`. It has 16,416 rows from 42 runs, plus `final_data/meta/`.
- **Comparison tables** (300 held-out questions, paired bootstrap):
  - `results/v4/compare_vs_baseline.md`
  - `results/v4/compare_vs_combo.md`
  - `results/v4/compare_evolving.md`
  - `results/v5/compare_vs_baseline.md`
  - `results/v5/compare_vs_combo_ngram.md`
- **Narrative, review notes and every protocol change:** `results.md`, sections "v4" and "v5" at the end.

## Headline numbers (held-out 300 questions, LLM seconds per question, accuracy)
| Config | LLM s/q | EX |
|---|---|---|
| baseline (v5; 3 question orders: 42.3 / 45.3 / 43.0%) | 37.9 | 42.3% |
| combo + n-gram speculative decoding (2 orders) | 13.2 | 50.0% |
| fair reference: full schema cached + short thoughts + loop stop + n-gram | 14.4 | 47.7% |
| **no thoughts + verified memory + trust + n-gram** (`v5_nothink_mem_ngram`) | **6.3 (−83%)** | 50.0% |
| **uncertainty-gated thinking + verified memory + n-gram** (`v5_ugt_ngram`) | 11.5 (−70%) | **55.3% (+13.0 [+7, +19])** |
| Database-change runs: memory refreshed incrementally vs. no memory | −8.5 s [−12.2, −5.0] | n.s. |

**Negative results to report:**
- **submit_draft:** the lossless verified draft was accepted 75% of the time but saved nothing, because the prompt-logprobs requests bypass the prefix cache.
- **branch_on_error** and **plan_cache:** no gain.
- **Echo of earlier turns:** hurts accuracy, and the effect is unstable across question orders.
- **Typed thoughts:** hurt accuracy.
- **Tool/action speculation:** worth at most about 0.1%, because tools are only that share of the time.
- **Memory that is never updated** (database-change runs) saves no time.

## Caveats for the paper
- **Repeat before claiming:** `v5_ugt_ngram` and `v5_nothink_mem_ngram` each ran once.
- **Accuracy noise:** single-run differences of about 3–4 points are noise.
- **LLM time vs. load:** "LLM s" depends on batch load (8 databases in parallel), and the n-gram speedup is 1.74× at batch 1 but 1.41× at batch 8. Report output tokens alongside time.
- **Thresholds tuned on held-out traces:** some v4 thresholds were motivated by held-out v3 traces. UGT (v5) is calibrated on the design split only. Both are written up in `results.md`.
- **Suffix decoding** (arctic-inference) does not install on vLLM 0.31 / torch 2.13, so it was dropped.

## Code map (new since the midterm)
- `rr/maintained_memory.py`: memory under database changes (dependencies, refresh/invalidate/flush policies).
- `scripts/make_change_stream.py`: the change workload. `bird_meta/changes_v1.json` holds 96 changes with rewritten, execution-checked gold.
- `rr/memory_v5.py`: verified memory (key-join check, example values, column-location facts, optional echo).
- `rr/submit_mechs.py`: submit_gate, ugt / ugt_probe, typed_thoughts, trust_memory, think_before_sql, loop_stop_strict, submit_draft.
- `rr/reasoning_mechs.py`: adaptive_thoughts, no_thoughts, branch_on_error, plan_cache.
- `scripts/calibrate_ugt.py`: sets the UGT thresholds from the design split.
- `scripts/spec_replay.py`: offline speculative-decoding replay.
- **Run lists:** `chtc/runs_v4.txt`, `chtc/runs_v5a.txt`, `chtc/runs_v5b.txt`, `chtc/run_v5.sh`. `chtc/run_job.sh` supports `SPEC=ngram`.
- **Rerun a condition:** `RUNS_DIR=runs_x bash reasonreuse/scripts/run_all.sh <runs file>` (see the comments in `run_v5.sh`).

## GPU / GCP notes
- **L4 availability:** L4 capacity was out of stock in most zones on 11/25–11/29. The original VM came back on retry.
- **The VM disk** (`instance-20261030-205415`) still holds the raw runs, including database copies. Snapshot `rr-v5-final` is a copy of it.
- **To read the disk without a GPU:** create an e2 VM from the snapshot (`--create-disk source-snapshot=rr-v5-final`), copy what you need, then delete that VM.
- **Next GPU session should do:**
  - repeats of the two best configs, at 2 more question orders each;
  - single-worker (batch-1) latency for the headline configs.
