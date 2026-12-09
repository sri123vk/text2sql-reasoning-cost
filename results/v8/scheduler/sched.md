# Scheduling benchmark (Idea 4)

Latency = question arrival to answer. TTFT est. = client queue + server time to first token. Prefix hit = cached / prompt tokens (vLLM counters). GPU util: nvidia-smi mean, or FakeEngine busy share for dry runs (not a GPU number).

| Run | Policy | Driver | N | Q | Makespan s | Q/min | p50 s | p95 s [95% CI] | p99 s | Queue/req s | TTFT est s | Prefix hit | KV mean/max | Waiting | Preempt | GPU util | Idle s | Hot admits | EX | SLO met |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| sched_fcfs_barrier_n64 | fcfs | barrier | 64 | 398 | 1657.0 | 14.41 | 975.9 | 1551.4 [1540.7, 1559.0] | 1624.4 | 0.00 | 0.37 | 85.9% | 16.9%/70.6% | 0.0 | 0 | 92.6% | 73159 | 99.6% | 44.0% | - |
| sched_aff_las_len_n64 | aff_las_len | steal | 64 | 398 | 932.1 | 25.62 | 195.9 | 335.5 [324.6, 373.4] | 442.1 | 0.00 | 0.43 | 88.6% | 30.5%/79.2% | 0.0 | 0 | 99.8% | 0 | 95.3% | 51.0% | - |
| sched_fcfs_steal_n64 | fcfs | steal | 64 | 398 | 482.5 | 49.49 | 206.9 | 364.0 [349.6, 386.8] | 413.6 | 0.00 | 0.44 | 88.5% | 50.7%/91.5% | 0.0 | 0 | 99.8% | 0 | 95.7% | 51.5% | - |

## Against FCFS in the same (agents, driver) group

| N | Driver | Policy | Makespan x | Q/min x | p95 x | p99 x | EX diff (pp) | right only here / only FCFS | McNemar p |
|---|---|---|---|---|---|---|---|---|---|
| 64 | steal | aff_las_len (vs sched_fcfs_steal_n64) | 1.93 | 0.52 | 0.92 | 1.07 | -0.5 | 21 / 23 | 0.880 |

## Against today's setup (fcfs + per-database barrier) at the same N

| N | Run | Makespan x | Q/min x | p50 x | p95 x | Worker idle s (today -> this) |
|---|---|---|---|---|---|---|
| 64 | sched_aff_las_len_n64 | 0.56 | 1.78 | 0.20 | 0.22 | 73159 -> 0 |
| 64 | sched_fcfs_steal_n64 | 0.29 | 3.43 | 0.21 | 0.23 | 73159 -> 0 |
