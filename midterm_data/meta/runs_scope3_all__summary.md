| run | memory | agents | workload | publish | verify | n | EX | steps | prompt_tok | computed_prompt_tok | output_tok | cache_hit | llm_s_per_q | wall_s | q_per_min | output_tok_per_s | facts_admitted | facts_rejected | shadow_false_rate | vllm_prefix_hit_rate | vllm_peak_kv_usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| s3all_none_n8 | none | 8 | users | question | on | 300 | 0.430 | 6.807 | 9864.3 | 1348.3 | 591.7 | 0.863 | 38.7 | 1884.6 | 9.551 | 94.2 | 0 | 0 | - | 0.863 | 0.378 |
| s3all_private_n8 | private | 8 | users | question | on | 300 | 0.457 | 5.607 | 8782.5 | 1046.5 | 576.0 | 0.881 | 36.9 | 2217.0 | 8.119 | 77.9 | 571 | 264 | 0.316 | 0.881 | 0.368 |
| s3all_shared_n8 | shared | 8 | users | question | on | 300 | 0.500 | 4.840 | 7534.1 | 853.8 | 502.6 | 0.887 | 32.0 | 2167.2 | 8.306 | 69.6 | 171 | 131 | 0.434 | 0.887 | 0.220 |

Shadow false facts by kind (false/checked):
- s3all_none_n8: {}
- s3all_private_n8: {'tables': '0/88', 'schema': '0/288', 'join': '6/175', 'failure': '258/282', 'values': '0/2'}
- s3all_shared_n8: {'tables': '0/11', 'schema': '0/64', 'failure': '128/148', 'join': '3/77', 'values': '0/2'}
