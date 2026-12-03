# Final load test: results

628 never-used BIRD questions (bird_meta/fresh_load.json: parity-passing, not in subset.json or fresh_v7.json), 11 databases, 8 agents per database, one L4 (Spot g2-standard-4), Qwen2.5-Coder-7B on vLLM 0.31.0. Steady state = middle 80% of completions. Regenerate with:

    python3 scripts/analysis/final/load_test_analysis.py results/final_load_test

```
run                           n   EX% wall_min  q/min ss_q/min lat_p50 lat_p95 steps llm_s/q
load_none_L16               628  39.8     39.7   15.8     17.2    31.0   113.5  6.64    42.7
load_none_L32               628  40.1     27.4   22.9     23.7    38.6   141.5  6.54    53.0
load_none_L64               628  38.7     22.2   28.3     35.2    58.7   199.1  6.50    78.8
load_none_L64_r2            628  41.9     18.9   33.3     36.1    59.1   214.4  6.39    74.4
load_none_L64_r3            628  40.1     22.9   27.4     34.5    63.4   204.8  6.43    84.5
load_private_L64            628  45.5     14.9   42.3     48.2    45.1   182.8  4.86    62.4
load_private_strict_L64     628  46.0     15.8   39.7     51.0    45.5   172.5  4.76    60.1
load_shared_L16             628  49.0     28.1   22.4     21.6    21.5    82.6  4.34    30.2
load_shared_L32             628  50.2     18.4   34.1     38.0    25.8   108.5  4.35    35.5
load_shared_L64             628  49.7     13.4   46.8     64.1    34.7   145.3  4.21    46.0
load_shared_L64_r2          628  48.4     13.6   46.3     62.8    34.0   137.6  4.28    46.5
load_shared_L64_r3          628  49.8     13.1   48.0     62.3    36.6   133.4  4.31    49.2
load_shared_immediate_L64   628  52.1     13.7   45.9     57.2    42.6   143.4  4.21    54.6
load_shared_verifyoff_L64   628  47.6     11.7   53.9     67.0    36.6   124.3  4.27    46.3
load_shared_L16 vs load_none_L16: n=628 dEX=+9.2 [+5.7,+12.9] dbcluster[+4.8,+13.9]  wins/losses 105/47
load_shared_L32 vs load_none_L32: n=628 dEX=+10.0 [+6.2,+13.7] dbcluster[+6.1,+13.9]  wins/losses 108/45
load_shared_L64 vs load_none_L64: n=628 dEX=+11.0 [+7.3,+14.6] dbcluster[+6.5,+15.3]  wins/losses 110/41
load_shared_L64 vs load_private_L64: n=628 dEX=+4.1 [+1.0,+7.3] dbcluster[+0.0,+8.2]  wins/losses 70/44
load_shared_L64 vs load_shared_verifyoff_L64: n=628 dEX=+2.1 [-0.8,+4.9] dbcluster[-1.0,+5.0]  wins/losses 50/37
load_shared_L64 vs load_shared_immediate_L64: n=628 dEX=-2.4 [-5.4,+0.5] dbcluster[-5.5,+0.3]  wins/losses 37/52
```

## Pooled comparisons at 64 agents (3 runs per setup, per-question correctness averaged over runs)

| Comparison | Δ accuracy (points) | 95% paired CI | Database-cluster CI |
| --- | --- | --- | --- |
| Shared, strict (3 runs) vs no memory (3 runs) | +9.1 | +6.1 to +12.2 | +5.6 to +13.0 |
| Shared, strict (3 runs) vs private memory, strict check | +3.3 | +0.6 to +6.1 | +0.8 to +5.9 |
| Private, strict check vs private, basic check | +0.5 | −2.4 to +3.3 | −2.4 to +5.0 |
| Shared, check off vs shared, strict (3 runs) | −1.7 | −4.1 to +0.7 | – |
| Shared, immediate publishing vs shared, strict (3 runs) | +2.8 | +0.3 to +5.3 | – |

Steady-state throughput at 64 agents, mean of 3 runs: shared 63.1 q/min (64.1, 62.8, 62.3) vs none 35.3 (35.2, 36.1, 34.5): +79% (+74% to +82% per pair of runs). Private, strict check 51.0; immediate publishing 57.2 (−9%); check off 67.0 (+6%).
vLLM peak KV-cache usage at 64 agents: none 0.999 / 0.988 / 0.999; shared 0.776 / 0.741 / 0.947; private 0.999.
Proposed facts that were false (shadow check), shared strict run 1: 66% overall; "does not exist" 205/224 (92%); joins 114/183 (62%). 168 admitted, 319 rejected.
