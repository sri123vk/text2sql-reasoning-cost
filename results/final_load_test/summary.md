| run | memory | agents | workload | publish | verify | n | EX | steps | prompt_tok | computed_prompt_tok | output_tok | cache_hit | llm_s_per_q | wall_s | q_per_min | output_tok_per_s | facts_admitted | facts_rejected | shadow_false_rate | vllm_prefix_hit_rate | vllm_peak_kv_usage |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| load_none_L16 | none | 8 | users | question | on | 628 | 0.398 | 6.642 | 9175.5 | 1247.2 | 603.8 | 0.864 | 42.7 | 2384.5 | 15.8 | 159.0 | 0 | 0 | - | 0.864 | 0.725 |
| load_none_L32 | none | 8 | users | question | on | 628 | 0.401 | 6.540 | 8740.5 | 1159.5 | 612.6 | 0.867 | 53.0 | 1645.2 | 22.9 | 233.8 | 0 | 0 | - | 0.867 | 0.775 |
| load_none_L64 | none | 8 | users | question | on | 628 | 0.387 | 6.497 | 8410.4 | 1372.1 | 593.8 | 0.837 | 78.8 | 1333.9 | 28.2 | 279.6 | 0 | 0 | - | 0.837 | 0.999 |
| load_none_L64_r2 | none | 8 | users | question | on | 628 | 0.419 | 6.395 | 7981.0 | 1138.6 | 566.7 | 0.857 | 74.4 | 1132.1 | 33.3 | 314.4 | 0 | 0 | - | 0.857 | 0.988 |
| load_none_L64_r3 | none | 8 | users | question | on | 628 | 0.401 | 6.425 | 8291.7 | 1691.5 | 577.6 | 0.796 | 84.5 | 1375.6 | 27.4 | 263.7 | 0 | 0 | - | 0.796 | 0.999 |
| load_private_L64 | private | 8 | users | question | on | 628 | 0.455 | 4.863 | 6975.4 | 1082.6 | 482.3 | 0.845 | 62.4 | 891.4 | 42.3 | 339.8 | 762 | 269 | 0.261 | 0.845 | 0.999 |
| load_private_strict_L64 | private | 8 | users | question | strict | 628 | 0.460 | 4.758 | 6360.0 | 967.0 | 470.3 | 0.848 | 60.1 | 950.3 | 39.7 | 310.8 | 719 | 410 | 0.363 | 0.848 | 0.999 |
| load_shared_L16 | shared | 8 | users | question | strict | 628 | 0.490 | 4.341 | 6018.5 | 619.2 | 447.3 | 0.897 | 30.2 | 1685.7 | 22.4 | 166.6 | 173 | 313 | 0.644 | 0.897 | 0.375 |
| load_shared_L32 | shared | 8 | users | question | strict | 628 | 0.502 | 4.346 | 5992.6 | 607.0 | 434.8 | 0.899 | 35.5 | 1103.7 | 34.1 | 247.4 | 172 | 322 | 0.652 | 0.899 | 0.662 |
| load_shared_L64 | shared | 8 | users | question | strict | 628 | 0.497 | 4.205 | 5586.9 | 582.6 | 427.5 | 0.896 | 46.0 | 805.4 | 46.8 | 333.3 | 168 | 319 | 0.655 | 0.896 | 0.776 |
| load_shared_L64_r2 | shared | 8 | users | question | strict | 628 | 0.484 | 4.275 | 5784.7 | 601.8 | 433.9 | 0.896 | 46.5 | 814.6 | 46.3 | 334.5 | 172 | 378 | 0.687 | 0.896 | 0.741 |
| load_shared_L64_r3 | shared | 8 | users | question | strict | 628 | 0.498 | 4.309 | 5984.4 | 636.0 | 423.3 | 0.894 | 49.2 | 785.4 | 48.0 | 338.5 | 186 | 304 | 0.620 | 0.894 | 0.947 |
| load_shared_immediate_L64 | shared | 8 | users | immediate | strict | 628 | 0.521 | 4.205 | 5770.5 | 1300.4 | 409.1 | 0.775 | 54.6 | 821.4 | 45.9 | 312.8 | 169 | 340 | 0.668 | 0.775 | 0.698 |
| load_shared_verifyoff_L64 | shared | 8 | users | question | off | 628 | 0.476 | 4.266 | 5969.7 | 670.0 | 418.7 | 0.888 | 46.3 | 699.3 | 53.9 | 376.0 | 245 | 0 | 0.233 | 0.888 | 0.717 |

Shadow false facts by kind (false/checked):
- load_none_L16: {}
- load_none_L32: {}
- load_none_L64: {}
- load_none_L64_r2: {}
- load_none_L64_r3: {}
- load_private_L64: {'tables': '0/88', 'schema': '0/363', 'join': '8/274', 'failure': '261/303', 'values': '0/3'}
- load_private_strict_L64: {'tables': '0/88', 'schema': '0/362', 'join': '150/375', 'failure': '260/302', 'values': '0/2'}
- load_shared_L16: {'tables': '0/11', 'schema': '0/67', 'failure': '199/223', 'join': '114/183', 'values': '0/2'}
- load_shared_L32: {'tables': '0/11', 'schema': '0/66', 'failure': '191/211', 'join': '131/204', 'values': '0/2'}
- load_shared_L64: {'tables': '0/11', 'schema': '0/67', 'failure': '205/224', 'join': '114/183', 'values': '0/2'}
- load_shared_L64_r2: {'tables': '0/11', 'schema': '0/66', 'failure': '256/278', 'join': '122/191', 'values': '0/4'}
- load_shared_L64_r3: {'tables': '0/11', 'schema': '0/69', 'failure': '184/216', 'join': '120/191', 'values': '0/3'}
- load_shared_immediate_L64: {'tables': '0/11', 'schema': '0/71', 'failure': '203/216', 'join': '137/207', 'values': '0/4'}
- load_shared_verifyoff_L64: {'tables': '0/11', 'schema': '0/66', 'failure': '48/71', 'join': '9/96', 'values': '0/1'}
