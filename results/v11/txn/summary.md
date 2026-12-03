| run | memory | agents | workload | publish | verify | n | EX | steps | prompt_tok | computed_prompt_tok | output_tok | cache_hit | llm_s_per_q | wall_s | q_per_min | output_tok_per_s | facts_admitted | facts_rejected | shadow_false_rate | vllm_prefix_hit_rate | vllm_peak_kv_usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v11_board_rc_nothink | board | 8 | - | - | strict | 109 | 0.358 | 4.651 | 5601.7 | 1017.3 | 108.8 | 0.818 | 6.555 | 157.0 | 41.7 | 75.5 | 0 | 0 | - | 0.818 | 0.125 |
| v11_txn_snap_nothink | txn | 8 | - | - | on | 109 | 0.330 | 4.569 | 7730.0 | 1036.6 | 106.6 | 0.866 | 6.734 | 158.9 | 41.2 | 73.1 | 0 | 0 | - | 0.866 | 0.135 |

Shadow false facts by kind (false/checked):
- v11_board_rc_nothink: {}
- v11_txn_snap_nothink: {}
