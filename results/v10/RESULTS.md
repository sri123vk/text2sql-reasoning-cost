# v10: Add-ons on Top of the Best Agent

The best agent is no thinking + verified memory + n-gram decoding. These runs use 300 held-out questions with evidence, order 0, and the same GPU for every run. `v10_ref` re-runs the best agent as the reference. Run list: `chtc/runs_v10_on6s.txt`. All 7 runs are finished.

| Run | LLM s/q | Steps | Output tok/q | EX |
|---|---|---|---|---|
| `v10_ctlstop` | 5.95 | 4.10 | 116 | 51.3% |
| `v10_dedup` | 6.15 | 4.23 | 120 | 50.0% |
| `v10_gate` | 5.63 | 4.28 | 91 | 51.0% |
| `v10_graph` | 6.31 | 4.37 | 122 | 49.0% |
| `v10_lstop` | 6.03 | 4.21 | 119 | 51.0% |
| `v10_mem8k` | 6.18 | 4.34 | 120 | 51.3% |
| `v10_ref` | 6.23 | 4.32 | 122 | 51.0% |

## Findings

- **Submit gate:** submits the last query when it returned rows and P(submit) ≥ 0.9. It takes LLM time from 6.23 to 5.63 s (−9.6%) and output tokens from 122 to 91, with no accuracy change.
- **Controller, stop arms only:** 5.95 s at 51.3%. On the slower UGT agent it had lost 2–4 points.
- **Learned stop:** 6.03 s at the same accuracy.
- **Dedup actions:** 6.15 s at 50.0%; almost no effect.
- **Reasoning graph (joins):** 6.31 s at 49.0%; slightly slower and 2 points lower, so no gain.
- **8k memory prefix:** 6.18 s at 51.3%; about the same as the reference.
- The combined run (gate + learned stop) is in `results/v11`: 5.53 s at 52.0%.
