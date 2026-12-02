| run | memory | agents | workload | publish | verify | n | EX | steps | prompt_tok | computed_prompt_tok | output_tok | cache_hit | llm_s_per_q | wall_s | q_per_min | output_tok_per_s | facts_admitted | facts_rejected | shadow_false_rate | vllm_prefix_hit_rate | vllm_peak_kv_usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| s6_inject_verify_off | shared | 8 | users | question | off | 109 | 0.523 | 3.679 | 5846.2 | 568.7 | 374.1 | 0.903 | 23.6 | 461.9 | 14.2 | 88.3 | 99 | 0 | 0.455 | 0.903 | 0.105 |
| s6_inject_verify_on | shared | 8 | users | question | on | 109 | 0.523 | 4.183 | 6618.9 | 679.6 | 488.2 | 0.897 | 30.8 | 932.1 | 7.016 | 57.1 | 58 | 68 | 0.540 | 0.897 | 0.177 |
| s6_inject_verify_strict | shared | 8 | users | question | strict | 109 | 0.532 | 4.037 | 6018.4 | 703.8 | 385.3 | 0.883 | 24.5 | 518.7 | 12.6 | 81.0 | 47 | 78 | 0.624 | 0.883 | 0.153 |
| s6_shared_strict | shared | 8 | users | question | strict | 109 | 0.505 | 4.202 | 6480.5 | 744.5 | 407.7 | 0.885 | 26.0 | 604.1 | 10.8 | 73.6 | 46 | 41 | 0.471 | 0.885 | 0.150 |

Shadow false facts by kind (false/checked):
- s6_inject_verify_off: {'failure': '26/26', 'values': '17/17', 'join': '2/37', 'schema': '0/16', 'tables': '0/3'}
- s6_inject_verify_on: {'failure': '49/51', 'values': '17/17', 'join': '2/36', 'tables': '0/3', 'schema': '0/19'}
- s6_inject_verify_strict: {'failure': '48/50', 'values': '17/17', 'join': '13/36', 'tables': '0/3', 'schema': '0/19'}
- s6_shared_strict: {'tables': '0/3', 'schema': '0/18', 'join': '12/35', 'failure': '29/31'}
