| run | memory | agents | workload | publish | verify | n | EX | steps | prompt_tok | computed_prompt_tok | output_tok | cache_hit | llm_s_per_q | wall_s | q_per_min | output_tok_per_s | facts_admitted | facts_rejected | shadow_false_rate | vllm_prefix_hit_rate | vllm_peak_kv_usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v11_private_nothink | private | 8 | users | question | strict | 109 | 0.431 | 4.422 | 4531.1 | 953.4 | 114.8 | 0.790 | 6.551 | 101.2 | 64.6 | 123.6 | 158 | 27 | 0.146 | 0.790 | 0.128 |
| v11_shared_nothink | shared | 8 | users | question | strict | 109 | 0.440 | 4.486 | 5265.7 | 922.0 | 108.5 | 0.825 | 6.437 | 100.5 | 65.0 | 117.6 | 43 | 27 | 0.386 | 0.825 | 0.106 |

Shadow false facts by kind (false/checked):
- v11_private_nothink: {'tables': '0/24', 'schema': '0/102', 'join': '4/34', 'failure': '23/25'}
- v11_shared_nothink: {'tables': '0/3', 'schema': '0/25', 'failure': '21/22', 'join': '6/20'}
