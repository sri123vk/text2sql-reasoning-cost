| run | memory | agents | workload | publish | verify | n | EX | steps | prompt_tok | computed_prompt_tok | output_tok | cache_hit | llm_s_per_q | wall_s | q_per_min | output_tok_per_s | facts_admitted | facts_rejected | shadow_false_rate | vllm_prefix_hit_rate | vllm_peak_kv_usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| s3_none_n16 | none | 16 | users | question | on | 109 | 0.450 | 5.908 | 7371.1 | 1203.8 | 494.1 | 0.837 | 35.5 | 375.7 | 17.4 | 143.3 | 0 | 0 | - | 0.837 | 0.312 |
| s3_none_n4 | none | 4 | users | question | on | 109 | 0.459 | 5.807 | 7601.9 | 1255.4 | 481.8 | 0.835 | 30.1 | 854.5 | 7.653 | 61.5 | 0 | 0 | - | 0.835 | 0.168 |
| s3_none_n8 | none | 8 | users | question | on | 109 | 0.431 | 6.018 | 7910.5 | 1228.2 | 507.6 | 0.845 | 33.3 | 513.2 | 12.7 | 107.8 | 0 | 0 | - | 0.845 | 0.238 |
| s3_private_n8 | private | 8 | users | question | on | 109 | 0.505 | 4.606 | 6305.7 | 779.8 | 465.0 | 0.876 | 29.4 | 592.0 | 11.0 | 85.6 | 167 | 85 | 0.337 | 0.876 | 0.199 |
| s3_shared_n16 | shared | 16 | users | question | on | 109 | 0.532 | 4.890 | 7358.2 | 835.5 | 456.2 | 0.886 | 31.3 | 393.2 | 16.6 | 126.5 | 49 | 51 | 0.510 | 0.886 | 0.263 |
| s3_shared_n4 | shared | 4 | users | question | on | 109 | 0.486 | 4.422 | 8200.2 | 841.1 | 442.5 | 0.897 | 27.4 | 823.8 | 7.939 | 58.6 | 47 | 64 | 0.577 | 0.897 | 0.324 |
| s3_shared_n8 | shared | 8 | users | question | on | 109 | 0.532 | 3.972 | 5365.9 | 643.7 | 376.2 | 0.880 | 23.7 | 468.4 | 14.0 | 87.5 | 46 | 56 | 0.549 | 0.880 | 0.138 |
| s3_shared_n8_epoch5 | shared | 8 | users | epoch:5 | on | 109 | 0.541 | 4.431 | 8272.3 | 981.7 | 412.2 | 0.881 | 26.6 | 571.7 | 11.4 | 78.6 | 50 | 37 | 0.425 | 0.881 | 0.314 |
| s3_shared_n8_immediate | shared | 8 | users | immediate | on | 109 | 0.514 | 4.670 | 7021.9 | 1795.8 | 474.6 | 0.744 | 31.9 | 665.9 | 9.821 | 77.7 | 46 | 66 | 0.589 | 0.744 | 0.128 |
| s3_shared_n8_noverify | shared | 8 | users | question | off | 109 | 0.514 | 3.725 | 4762.9 | 594.5 | 351.7 | 0.875 | 22.2 | 390.2 | 16.8 | 98.3 | 60 | 0 | 0.200 | 0.875 | 0.157 |

Shadow false facts by kind (false/checked):
- s3_none_n16: {}
- s3_none_n4: {}
- s3_none_n8: {}
- s3_private_n8: {'tables': '0/24', 'schema': '0/77', 'join': '0/62', 'failure': '85/89'}
- s3_shared_n16: {'tables': '0/3', 'schema': '0/20', 'join': '0/23', 'failure': '51/53', 'values': '0/1'}
- s3_shared_n4: {'tables': '0/3', 'schema': '0/15', 'join': '2/28', 'failure': '62/65'}
- s3_shared_n8: {'tables': '0/3', 'schema': '0/18', 'failure': '54/55', 'join': '2/26'}
- s3_shared_n8_epoch5: {'tables': '0/3', 'schema': '0/20', 'failure': '35/38', 'join': '2/26'}
- s3_shared_n8_immediate: {'tables': '0/3', 'schema': '0/19', 'join': '4/26', 'failure': '62/64'}
- s3_shared_n8_noverify: {'tables': '0/3', 'schema': '0/19', 'failure': '10/13', 'join': '2/25'}
