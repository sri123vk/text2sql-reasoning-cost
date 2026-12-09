# v11: Best Agent, Combined Add-ons and Multi-Agent Runs

All runs use the best agent (no thinking + verified memory + n-gram decoding). Run lists: `chtc/runs_v11_best.txt`, `chtc/runs_v11_concurrent_nothink.txt` and `chtc/runs_v11_txn_nothink.txt`.

## Combined add-ons (single agent, 300 held-out questions, same setup as v10)

| Run | LLM s/q | Steps | Output tok/q | EX |
|---|---|---|---|---|
| `v10_ref` (best agent) | 6.23 | 4.32 | 122 | 51.0% |
| `v10_gate` (+ submit gate) | 5.63 | 4.28 | 91 | 51.0% |
| **`v11_best` (+ submit gate + learned stop)** | **5.53** | 4.32 | 90 | **52.0%** |

Together the two add-ons give the fastest single-agent setup: −11% LLM time vs the reference, at the same or slightly higher accuracy (+1.0 points, one run).

## Shared memory across 8 concurrent agents (109 questions, evidence on)

| Run | EX | LLM s/q | Wall s | q/min | Prompt-cache hit | Facts admitted | Shadow false rate |
|---|---|---|---|---|---|---|---|
| `v11_private_nothink` | 43.1% | 6.55 | 101.2 | 64.6 | 0.790 | 158 | 0.146 |
| `v11_shared_nothink` | 44.0% | 6.44 | 100.5 | 65.0 | 0.825 | 43 | 0.386 |

With the best agent, shared memory is about the same as private memory: +0.9 points and ≈ the same throughput. The earlier gains from sharing came mostly from saving exploration; with verified memory and no thinking, little exploration is left to save.

## Transactional memory under concurrent data changes (8 agents, 109 questions, `changes_conc_p4`)

| Run | EX | LLM s/q | Wall s | q/min | Stale reads | Stale reads used |
|---|---|---|---|---|---|---|
| `v11_board_rc_nothink` (read committed) | 35.8% | 6.56 | 157.0 | 41.7 | 10 | 2 |
| `v11_txn_snap_nothink` (snapshot / MVCC) | 33.0% | 6.73 | 158.9 | 41.2 | **0** | **0** |

As with the thinking agent, snapshot transactions remove all stale reads (10 → 0) for about +3% LLM time. Accuracy here is 2.8 points lower; on 109 questions that is 3 questions, within noise. Each setting has one run.
