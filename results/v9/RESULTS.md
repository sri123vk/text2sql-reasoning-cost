# v9: Best Agent Under Data Changes

The best agent is no thinking + verified (maintained) memory + n-gram decoding. These runs use the 96-change stream (`changes_v1`), 300 held-out questions, no evidence and 6 workers. They are the same setup as the v4/v5 evolving runs, but with the best agent. Run list: `chtc/runs_v9_evo_nothink.txt`.

| Run | LLM s/q | Steps | Output tok/q | EX |
|---|---|---|---|---|
| `evo9_nothink_invalidate` | 6.32 | 4.91 | 124 | 33.0% |
| `evo9_nothink_nomem` | 6.77 | 5.77 | 139 | 28.7% |
| `evo9_nothink_refresh` | 6.08 | 4.72 | 122 | 35.3% |
| `evo9_nothink_stale` | 6.39 | 4.95 | 129 | 31.7% |

## Findings

- Under data changes the best agent stays at about 6 s per question. The older thinking agent took 31–42 s in the same test.
- Refresh is both the fastest and the most accurate policy: +6.6 points vs no memory and +3.6 vs never-updated memory.
- Unlike the older agent, never-updated (verified) memory is still better than no memory here.
- Each policy has one run.
