# v7 frozen analysis report

Orders used: o0, o1, o2 (3 of 3); questions: 400 (union 400; 0 not present in every run)

- baseline: runs_v7/v7_baseline_o0 (errors.jsonl: 0); runs_v7/v7_baseline_o1 (errors.jsonl: 0); runs_v7/v7_baseline_o2 (errors.jsonl: 0)
- baseline_ngram: runs_v7/v7_baseline_ngram_o0 (errors.jsonl: 0); runs_v7/v7_baseline_ngram_o1 (errors.jsonl: 0); runs_v7/v7_baseline_ngram_o2 (errors.jsonl: 0)
- combo_ngram: runs_v7/v7_combo_ngram_o0 (errors.jsonl: 0); runs_v7/v7_combo_ngram_o1 (errors.jsonl: 0); runs_v7/v7_combo_ngram_o2 (errors.jsonl: 0)
- mem_ngram: runs_v7/v7_mem_ngram_o0 (errors.jsonl: 0); runs_v7/v7_mem_ngram_o1 (errors.jsonl: 0); runs_v7/v7_mem_ngram_o2 (errors.jsonl: 0)
- ugt_ngram: runs_v7/v7_ugt_ngram_o0 (errors.jsonl: 0); runs_v7/v7_ugt_ngram_o1 (errors.jsonl: 1); runs_v7/v7_ugt_ngram_o2 (errors.jsonl: 0)
- nothink_mem_ngram: runs_v7/v7_nothink_mem_ngram_o0 (errors.jsonl: 0); runs_v7/v7_nothink_mem_ngram_o1 (errors.jsonl: 0); runs_v7/v7_nothink_mem_ngram_o2 (errors.jsonl: 0)

## All runs (per order and order-pooled)

| Config | Order | EX % | Output tok/q | LLM s/q | Uncached prompt tok/q | Steps/q |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | o0 | 44.5 | 554.9 | 35.77 | 1111 | 6.36 |
| baseline | o1 | 44.2 | 561.9 | 36.25 | 1100 | 6.39 |
| baseline | o2 | 44.2 | 551.8 | 35.37 | 1076 | 6.34 |
| **baseline** | pooled | **44.3** (range 44.2–44.5) | 556.2 | 35.80 | 1096 | 6.36 |
| baseline_ngram | o0 | 42.8 | 562.9 | 25.36 | 1089 | 6.33 |
| baseline_ngram | o1 | 44.2 | 572.0 | 25.03 | 1122 | 6.49 |
| baseline_ngram | o2 | 43.0 | 545.2 | 24.70 | 1097 | 6.26 |
| **baseline_ngram** | pooled | **43.3** (range 42.8–44.2) | 560.0 | 25.03 | 1103 | 6.36 |
| combo_ngram | o0 | 50.0 | 291.6 | 13.28 | 591 | 3.70 |
| combo_ngram | o1 | 49.8 | 289.1 | 13.10 | 601 | 3.69 |
| combo_ngram | o2 | 52.2 | 275.2 | 12.36 | 541 | 3.56 |
| **combo_ngram** | pooled | **50.7** (range 49.8–52.2) | 285.3 | 12.91 | 578 | 3.65 |
| mem_ngram | o0 | 51.7 | 201.8 | 10.32 | 425 | 3.26 |
| mem_ngram | o1 | 51.2 | 187.5 | 9.58 | 388 | 3.17 |
| mem_ngram | o2 | 50.7 | 196.5 | 10.12 | 428 | 3.22 |
| **mem_ngram** | pooled | **51.2** (range 50.7–51.7) | 195.3 | 10.01 | 414 | 3.22 |
| ugt_ngram | o0 | 53.0 | 248.2 | 11.84 | 458 | 3.37 |
| ugt_ngram | o1 | 51.7 | 245.3 | 11.63 | 480 | 3.42 |
| ugt_ngram | o2 | 54.0 | 259.1 | 11.97 | 457 | 3.45 |
| **ugt_ngram** | pooled | **52.9** (range 51.7–54.0) | 250.9 | 11.81 | 465 | 3.42 |
| nothink_mem_ngram | o0 | 51.7 | 122.8 | 6.48 | 845 | 4.38 |
| nothink_mem_ngram | o1 | 51.5 | 123.0 | 6.35 | 826 | 4.34 |
| nothink_mem_ngram | o2 | 53.2 | 120.7 | 6.21 | 813 | 4.35 |
| **nothink_mem_ngram** | pooled | **52.2** (range 51.5–53.2) | 122.2 | 6.34 | 828 | 4.36 |

## Primary family (Holm over these five, α = 0.05)

| ID | Comparison | Estimate | 95% paired CI | Cluster CI | raw p | Holm p | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| H1-cost | nothink_mem_ngram vs baseline, saving ≥ 70% | LLM s 82.3% [81.3, 83.2]; tokens 78.0% [76.5, 79.4] | – | – | 0.0001 | 0.0004 | Confirmed |
| H1-acc | nothink_mem_ngram vs baseline, EX (margin −3) | +7.8 pts | [+3.8, +11.7] | [+4.7, +10.7] | 0.0001 | 0.0004 | Confirmed |
| H2 | ugt_ngram vs baseline, EX | +8.6 pts | [+4.6, +12.5] | [+6.1, +11.5] | 2e-05 | 0.0001 | Confirmed (strong) |
| H3 | ugt_ngram vs mem_ngram, EX | +1.7 pts | [-0.7, +4.1] | [-0.2, +3.8] | 0.09586 | 0.09586 | Not confirmed (inconclusive) |
| H-equiv | nothink_mem_ngram vs combo_ngram, TOST ±5 | +1.5 pts | [-1.9, +4.8] | [-1.5, +4.6] | 0.0214 | 0.0428 | Confirmed (equivalent at ±5) |

**H1 overall:** Confirmed.  H2 per-order Δ: +8.5, +7.5, +9.8.

## Per-order exact McNemar (Holm across these tests)

| ID | Order | first right only | second right only | p | Holm p |
| --- | --- | --- | --- | --- | --- |
| H1-acc | o0 | 57 | 28 | 0.002195 | 0.01975 |
| H1-acc | o1 | 61 | 32 | 0.003462 | 0.02423 |
| H1-acc | o2 | 68 | 32 | 0.0004088 | 0.004497 |
| H2 | o0 | 68 | 34 | 0.0009865 | 0.009865 |
| H2 | o1 | 62 | 32 | 0.002587 | 0.0207 |
| H2 | o2 | 70 | 31 | 0.0001308 | 0.00157 |
| H3 | o0 | 27 | 22 | 0.5682 | 1 |
| H3 | o1 | 29 | 27 | 0.8939 | 1 |
| H3 | o2 | 32 | 19 | 0.09191 | 0.5515 |
| H-equiv | o0 | 45 | 38 | 0.5104 | 1 |
| H-equiv | o1 | 51 | 44 | 0.5384 | 1 |
| H-equiv | o2 | 46 | 42 | 0.7493 | 1 |

## TOST at ±3 and ±5 (90% paired CI)

| Comparison | Δ EX | 90% CI | equivalent ±3 | equivalent ±5 |
| --- | --- | --- | --- | --- |
| nothink_mem_ngram vs baseline | +7.8 | [+4.5, +11.1] | no | no |
| ugt_ngram vs baseline | +8.6 | [+5.2, +11.8] | no | no |
| ugt_ngram vs mem_ngram | +1.7 | [-0.2, +3.7] | no | yes |
| nothink_mem_ngram vs combo_ngram | +1.5 | [-1.3, +4.3] | no | yes |
| mem_ngram vs combo_ngram | +0.6 | [-1.8, +2.9] | yes | yes |
| baseline_ngram vs baseline | -1.0 | [-2.3, +0.3] | yes | yes |
| nothink_mem_ngram vs baseline_ngram | +8.8 | [+5.6, +12.0] | no | no |

## Secondary (pre-registered, CIs only; not used for headline claims)

**H4, step log-ratios of the order-pooled means** (fresh set; compare with the old-set CIs):

| Step | log-ratio LLM s [95% CI] | log-ratio tokens [95% CI] |
| --- | --- | --- |
| baseline → baseline_ngram | -0.358 [-0.394, -0.321] | +0.007 [-0.026, +0.042] |
| baseline_ngram → combo_ngram | -0.662 [-0.698, -0.625] | -0.675 [-0.734, -0.616] |
| combo_ngram → mem_ngram | -0.255 [-0.287, -0.223] | -0.379 [-0.424, -0.336] |
| mem_ngram → nothink_mem_ngram | -0.456 [-0.493, -0.417] | -0.469 [-0.526, -0.410] |
| baseline → nothink_mem_ngram | -1.730 [-1.786, -1.675] | -1.516 [-1.582, -1.449] |

- **H5** nothink_mem_ngram vs baseline_ngram, LLM s saving: 74.7% [73.6, 75.6] (target ≥ 70%)
- **H5** nothink_mem_ngram vs baseline_ngram, output tokens saving: 78.2% [76.6, 79.6] (target ≥ 70%)
- **H6** mem_ngram vs combo_ngram: EX +0.6 [-2.2, +3.4], output tokens -90.0 [-99.9, -80.2]
- **H7** nothink_mem_ngram vs combo_ngram, TOST ±3: not shown (90% CI [-1.3, +4.3])
- **H8** ugt_ngram vs baseline without card_games: +8.6 [+4.4, +12.9] (CI > 0). Share of the total gain by database:
    superhero 17%; financial 14%; card_games 13%; formula_1 11%; debit_card_specializing 11%; toxicology 10%; thrombosis_prediction 8%; european_football_2 8%; codebase_community 6%; student_club 3%; california_schools 2%
- **H9** baseline_ngram vs baseline: Δ -1.0, TOST ±3 equivalent (90% CI [-2.3, +0.3])

Corrected-gold sensitivity (section 5) needs scripts/rescore_corrected_gold.py and the corrected BIRD release; not run here.
