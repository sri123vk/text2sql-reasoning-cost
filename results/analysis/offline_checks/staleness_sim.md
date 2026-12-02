| k | stale reads/q | questions exposed | revalidations/q | reval DB ms/q | Prop. 4a predicted stale/q | stale in L(pred_sql) |
|---|---|---|---|---|---|---|
| 0 | 0.000 | 0.0% | 2.87 | 11.5 | 0.000 | - |
| 1 | 0.206 | 16.6% | 1.31 | 5.2 | 0.229 | 49% |
| 2 | 0.513 | 33.2% | 0.80 | 3.2 | 0.436 | 45% |
| 4 | 0.910 | 56.5% | 0.39 | 1.6 | 0.814 | 44% |
| 8 | 1.472 | 74.1% | 0.14 | 0.5 | 1.403 | 43% |
| inf | 1.643 | 75.6% | 0.00 | 0.0 | 1.662 | 42% |

Per-change falsification hazard by fact kind: failure 0.007 (1/144), join 0.041 (18/443), schema 0.056 (29/515), tables 0.000 (0/96), values 0.000 (0/17)
evo_safety.py (fact_truth_cache) content-invalid shown facts/q for evo_stale: 1.643 (exposed share 75.6%)
