| run | memory | agents | workload | publish | verify | n | EX | steps | prompt_tok | computed_prompt_tok | output_tok | cache_hit | llm_s_per_q | wall_s | q_per_min | output_tok_per_s | facts_admitted | facts_rejected | shadow_false_rate | vllm_prefix_hit_rate | vllm_peak_kv_usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v8_board_rc | board | 8 | - | - | strict | 109 | 0.321 | 6.633 | 11427.6 | 914.8 | 633.6 | 0.920 | 40.2 | 731.0 | 8.946 | 94.5 | 0 | 0 | - | 0.920 | 0.170 |
| v8_maintained_rc | maintained | 8 | - | - | on | 109 | 0.330 | 5.917 | 12713.5 | 879.4 | 605.7 | 0.931 | 38.8 | 723.9 | 9.035 | 91.2 | 0 | 0 | - | 0.931 | 0.204 |
| v8_txn_head_restart | txn | 8 | - | - | on | 109 | 0.339 | 5.954 | 13555.3 | 970.3 | 600.6 | 0.928 | 38.6 | 1044.1 | 6.264 | 62.7 | 0 | 0 | - | 0.927 | 0.231 |
| v8_txn_head_reverify | txn | 8 | - | - | on | 109 | 0.349 | 6.862 | 17118.8 | 1495.5 | 654.4 | 0.913 | 43.4 | 791.8 | 8.260 | 90.1 | 0 | 0 | - | 0.913 | 0.321 |
| v8_txn_nochange | txn | 8 | - | - | on | 109 | 0.385 | 4.284 | 7781.9 | 673.9 | 395.3 | 0.913 | 25.1 | 468.1 | 14.0 | 92.1 | 0 | 0 | - | 0.913 | 0.136 |
| v8_txn_snap | txn | 8 | - | - | on | 109 | 0.367 | 4.404 | 7702.4 | 700.8 | 420.3 | 0.909 | 26.9 | 547.1 | 12.0 | 83.7 | 0 | 0 | - | 0.909 | 0.150 |

Shadow false facts by kind (false/checked):
- v8_board_rc: {}
- v8_maintained_rc: {}
- v8_txn_head_restart: {}
- v8_txn_head_reverify: {}
- v8_txn_nochange: {}
- v8_txn_snap: {}
