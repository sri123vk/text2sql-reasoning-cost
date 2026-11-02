300 common questions

| Run | correct | steps | prompt_tok | uncached_prompt_tok | completion_tok | llm_s | db_s | flips (+/-) |
|---|---|---|---|---|---|---|---|---|
| baseline_noev | 0.270 | 6.8 | 9128.0 | 1214.7 | 588.9 | 38.674 | 0.039 | - |
| db_memory_noev | 0.343 (+0.07 [+0.02,+0.13]) | 5.0 (-1.86 [-2.32,-1.39]) | 6907.5 (-2220.42 [-3790.46,-652.23]) | 1068.7 (-146.02 [-274.66,-27.74]) | 495.7 (-93.21 [-161.52,-5.38]) | 32.676 (-6.00 [-10.54,-0.15]) | 0.020 (-0.02 [-0.05,-0.00]) | +49/-27 |

Prefix-cache hit share (cached / prompt tokens, summed over common questions):
  baseline_noev: 0.867
  db_memory_noev: 0.845
