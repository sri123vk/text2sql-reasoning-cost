# Handoff (updated 2026-12-01, late)

> **Start here:**
> - `docs/FULL_REPORT.md`: the whole project from the proposal to now, with every result.
> - `docs/STUDY_GUIDE.md`: concepts, key numbers, likely questions.
>
> **Other documents:**
> - Research: `docs/research/` (audit and roadmap, theory, generality; serving and the master agenda are in progress), `docs/literature_gaps.md`.
> - Presentation: `docs/presentation_dec3/`.
>
> **v6 status:** running on VM `rr-v4`. First repeats on all 398 questions:
> - no thoughts + verified memory: 53.5% and 52.8%;
> - UGT: 51.0%.

Branch: `maintained-memory` (not yet merged into `master`). Everything below is in this branch.

## Two-GPU handoff

| GPU | Run order |
|---|---|
| Teammate | Run fresh v7 first. Complete the six order-0 conditions, then orders 1 and 2. Run Idea 1 (transactional reasoning memory) as a separate batch. |
| Our `rr-v4` | Finish v6 and s6, then run Ideas 2 (reasoning graph), 3 and 6 (shared cost-aware controller), and 5 (speculative reasoning reuse). Advance the controller to held-out runs after its design-phase gate. |
| Idea 4 (scheduler) | For the deadline, use our GPU for three matched 64-agent runs: `sched_fcfs_barrier_n64`, `sched_fcfs_steal_n64`, and `sched_aff_las_len_n64`. Run the full sweep and overload stress tests separately. See the [scheduler manifest](chtc/runs_v8_sched.txt). |

This is the agreed split. The live v8 launcher was staged with Idea 1 and the full scheduler blocks A/B. Update those stages before they start to avoid duplicate work. For Idea 1, transfer the working-tree transactional bundle staged on `rr-v4` to the teammate’s VM. It includes `chtc/runs_v8_txn.txt`, `rr/txn_memory.py`, and the concurrent runner and change-stream generator. Use the manifest’s input preparation and launch commands. Read execution accuracy from its snapshot-aware `run_summary.json`.

### What fresh v7 tests

Earlier versions reused the original BIRD question subset during development. Fresh v7 tests whether the speed and accuracy findings carry over to **400 previously unused, parity-passing BIRD questions**. It keeps Qwen2.5-Coder-7B-Instruct and the serving settings fixed. It evaluates six frozen configurations in three seeded, per-database question orders, for **18 GPU conditions**:

1. Plain baseline
2. N-gram baseline
3. Short reasoning + loop stop + prefix memory with n-gram
4. Verified memory with submit gating and n-gram
5. Uncertainty-gated thinking with verified memory and n-gram
6. No thinking with verified memory and n-gram

Use matched n-gram baselines to isolate agent changes. Compare uncertainty-gated thinking against the verified-memory arm to estimate the incremental gain. Report output tokens, LLM seconds, and execution accuracy with paired and database-cluster intervals. Follow the preregistered rules for noninferiority, equivalence, Holm correction, and corrected-gold sensitivity. Freeze the analysis and dry-run it on v5 before inspecting v7 accuracy. Order 0 is an interim batch. Use all three orders for confirmatory claims and keep the fresh questions out of tuning. Qwen3 and verified-memory database-change tests have separate v7 manifests. [Preregistration](docs/preregistration_v7.md) · [Frozen run list](chtc/runs_v7_fresh.txt)

### Launch fresh v7 on the teammate’s VM

Run from the directory containing the checkout named `reasonreuse/` and the BIRD inputs `bird/duckdb/` and `bird/parity.json`. Activate the vLLM environment with DuckDB 2.0.0, set `HF_HOME` to the model cache if needed, and use a persistent terminal such as tmux.

```bash
mkdir -p runs_v5/v5_ugt_probe
cp reasonreuse/bird_meta/fresh_v7.json bird/fresh_v7.json
cp reasonreuse/results/v5/v5_ugt_probe/taus.json runs_v5/v5_ugt_probe/taus.json

grep '^v7_.*_o0,' reasonreuse/chtc/runs_v7_fresh.txt > /tmp/rr_v7_o0.txt
RUNS_DIR=runs_v7_fresh POWEROFF=0 bash reasonreuse/scripts/run_all.sh /tmp/rr_v7_o0.txt > run_v7_fresh_o0.log 2>&1

grep -E '^v7_.*_o[12],' reasonreuse/chtc/runs_v7_fresh.txt > /tmp/rr_v7_o12.txt
RUNS_DIR=runs_v7_fresh POWEROFF=0 bash reasonreuse/scripts/run_all.sh /tmp/rr_v7_o12.txt > run_v7_fresh_o12.log 2>&1
```

Expect six condition directories after order 0 and 18 after all orders. Keep both logs, all run directories, and GPU and serving metadata. Run all matched arms on the same machine. Monitor completion without inspecting accuracy until the analysis is frozen.

## What's new since the first handoff
- **Analysis layer:** `python scripts/analysis/make_all.py` regenerates `results/analysis/` (REPORT.md, CSVs, plots), from the existing v3/v4/v5 data with no GPU. It covers:
  - cost model, $ per 1k questions and memory break-even;
  - Pareto frontier and reasoning elasticity;
  - C1 characterization;
  - Holm-corrected McNemar over 98 comparisons, TOST equivalence and the cluster bootstrap;
  - the evolving-database safety metric.
- **Key results from the analysis:**
  - **Only one accuracy gain survives Holm:** `v5_ugt_ngram`, +13.0 points (cluster CI [+5.4, +21.5], p = 0.0016).
  - **"Accuracy unchanged" claims:** say "no detectable change", with the CI. TOST at ±3 points passes for only 3 of the 98 comparisons.
  - **$ per 1k questions** (L4 at $0.71/h): baseline $1.50; `v5_ugt_ngram` $0.39; `v5_nothink_mem_ngram` $0.22.
  - **Memory break-even:** memory pays for itself by question 1–3 of each database.
  - **Never-updated memory on changing databases:**
    - 75% of questions see stale facts;
    - those questions score 25.2% vs 31.9% with refresh (p = 0.017);
    - refresh/invalidate/flush show 0 stale facts, at about 10 ms per change.
- **Research plan:** `docs/research_plan.md`. It has the thesis (reasoning reuse as materialized views) and an item-by-item status of all three sets of reviewer suggestions.
- **v6 code** (commit `416b2f9`):
  - `rr/baselines.py`: semantic cache, and workflow memory in the style of Agent Workflow Memory.
  - Shared board: false-fact injection (`--inject-false`) and `--verify strict` (key-join check).
  - `--maintain-granularity column|table`.
  - Run lists `chtc/runs_v6.txt` and `chtc/runs_s6.txt`, plus `chtc/run_v6.sh`.
- **v6 is RUNNING** on the GPU VM `rr-v4` (us-central1-a; started 2026-12-01 20:38 UTC):
  - 22 run_agent conditions: repeats of the two best configs, the combo ablation, a memory-size sweep, the two baselines, table-level invalidation, single-worker latency.
  - Then 4 shared-board runs with injected false facts.
  - About 9–10 h; the VM powers off at the end. Results go to `~/runs_v6` and `~/runs_s6` on that VM, and will be copied into `results/v6`.
- **GPU note:** a kernel update broke the NVIDIA driver on boot (DKMS was built for the old kernel).
  - Fixed on `rr-v4` with `sudo apt-get install linux-headers-$(uname -r) && sudo dkms autoinstall -k $(uname -r)`.
  - Kernel packages are now on hold.
  - The original VM `instance-20261030-205415` will need the same fix the next time it starts.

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

