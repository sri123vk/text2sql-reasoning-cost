# v8 Results So Far (2026-12-03, about 01:45 UTC)

Computed from the per-question files in this folder (`*/scored.jsonl.gz`, `txn/*/run_summary.json`).

**Accuracy (EX)** is on the 300 held-out questions unless a section says otherwise.
**LLM s/q** is the summed LLM latency per question.

## Idea 3+6: cost-aware controller (held-out)

| Run | LLM s/q | Output tok/q | Steps | EX |
|---|---|---|---|---|
| `v8_h_ugt` (UGT, simple rule) | 11.7 | 243 | 3.4 | 54.7% |
| `v8_h_ugt_learnedstop` | 10.8 | 222 | 3.1 | 52.3% |
| `v8_h_ugt_ctlstop_s1` | 11.5 | 243 | 3.4 | 51.0% |
| `v8_h_ugt_ctlstop_s1000` | 12.1 | 261 | 3.5 | 50.0% |
| `v8_h_ctlfull_s1000` | 9.1 | 179 | 3.6 | 51.3% |

The design-set gain (+2–4 points over UGT) did not hold on held-out questions.

## Idea 2: reasoning graph under data changes (held-out, 96 changes, no evidence)

| Run | LLM s/q | Steps | EX |
|---|---|---|---|
| `evo8_graph_refresh` | 34.4 | 5.3 | 31.0% |

For comparison, maintained memory with refresh (v4) scored 31.3% at 31.3 s/q. The invalidate and stale graph variants were dropped to save GPU time.

## Idea 5: speculative reasoning reuse (held-out; all 10 runs)

| Run | LLM s/q | Steps | EX |
|---|---|---|---|
| `v8_baseline_ref` / `_o1` (plain agent, 2 orders) | 37.9 / 38.0 | 6.6 | 45.0 / 41.3% |
| `v8_spec_baseline` | 25.7 | 4.8 | 44.3% |
| `v8_specrel_baseline` / `_o1` (verified plans, 2 orders) | 25.2 / 27.5 | 4.7 / 4.6 | 44.7 / 45.7% |
| `v8_specrel_baseline_ngram` | 16.0 | 5.0 | 46.3% |
| `v8_specrel_cap2_baseline` (at most 2 steps) | 25.8 | 5.4 | 40.7% |
| `v8_specrel_short_loop_ngram` | 10.8 | 3.5 | 44.0% |
| `v8_specrel_ugt_ngram_dupmem` (UGT + memory + plans) | 10.8 | 3.3 | 47.7% |
| `v8_specrel_nothink_mem_ngram_dupmem` (best setup + plans) | 6.8 | 3.1 | 52.3% |

All 10 runs are done. On a plain agent, plans cut LLM time by about 31% at the same accuracy. On top of no thinking + verified memory (6.3 s, 52.6%, mean of 3 orders), they add nothing. With UGT + memory they lower accuracy (47.7% vs 52.6%).

## Idea 4: reasoning-aware scheduling (64 agents, all 398 questions)

| Run | Makespan | Q/min | GPU util | EX |
|---|---|---|---|---|
| `sched_fcfs_barrier_n64` | 1657 s | 14.4 | 92.6% | 44.0% |
| `sched_fcfs_steal_n64` | 483 s | 49.5 | 99.8% | 51.5% |
| `sched_aff_las_len_n64` | 932 s | 25.6 | 99.8% | 51.0% |

The full report is in `scheduler/sched.md`.

**Open check:** the EX difference between the barrier run and the other two should not come from the scheduler itself. Check for timeouts in the barrier run before claiming it.

## Idea 1: transactional memory (VM 2; 109 held-out questions, 3 databases, 8 agents, concurrent changes, no evidence)

| Run | Stale reads | Restarts | LLM s/q | Wall s | EX |
|---|---|---|---|---|---|
| `v8_board_rc` (shared board) | 186 | 0 | 40.2 | 731 | 32.1% |
| `v8_maintained_rc` (maintained memory) | 123 | 0 | 38.8 | 724 | 33.0% |
| `v8_txn_snap` (snapshot reads) | **0** | 0 | **26.9** | **547** | **36.7%** |
| `v8_txn_head_restart` | 23 | 89 | 55.0 | 1044 | 33.9% |
| `v8_txn_head_reverify` | 10 | 0 (89 re-verifies) | 43.4 | 792 | 34.9% |
| `v8_txn_nochange` (no data changes: upper bound) | 0 | 0 | 25.1 | 468 | 38.5% |

Each condition has one run. All 6 trimmed conditions are done; the summary table is `txn/summary.md`.

## SQL pilots / fast paths (VM 2; the base agent is no thinking + memory)

The `k[2]` → `k[2:]` typo was fixed and the runs were redone on VM 2.

| Run | Answered directly | LLM s/q | Steps | EX |
|---|---|---|---|---|
| `heldout_baseline` (base agent) | - | 6.18 | 4.42 | 48.3% |
| `heldout_graph` | - | 6.65 | 4.61 | 47.7% |
| `heldout_fast_4` (one-call SQL, threshold 4 chosen on design) | few | 6.14 | 4.04 | 45.0% |
| `ranked_schema` | 86 of 300 (47 of those correct) | 6.23 | 3.96 | 47.7% |
| `fragment_replay` (CPU replay) | - | 6.18 | 4.42 | 48.3% |

The model cascade (1.5B → 7B) **FAILED**: the second vLLM server did not start ("FATAL: vLLM did not start"; see `run_vm2_pilots.log`).

**Conclusion:** fast paths give no speed-up. The base agent already needs only about 4 LLM calls and 6 s per question, and the shortcut answers are less accurate.

## Run logs

`run_v8_*.log`, `run_vm2_txn.log`.
