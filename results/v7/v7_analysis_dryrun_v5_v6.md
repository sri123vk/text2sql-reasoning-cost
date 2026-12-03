# v7 frozen analysis report

Orders used: o0 (1 of 1); questions: 300 (union 300; 0 not present in every run)

- baseline: v5/v5_baseline (errors.jsonl: 0)
- baseline_ngram: v6/v6_baseline_ngram (errors.jsonl: 0)
- combo_ngram: v5/v5_combo_ngram (errors.jsonl: 0)
- mem_ngram: v5/v5_mem_ngram (errors.jsonl: 0)
- ugt_ngram: v5/v5_ugt_ngram (errors.jsonl: 0)
- nothink_mem_ngram: v5/v5_nothink_mem_ngram (errors.jsonl: 0)

## All runs (per order and order-pooled)

| Config | Order | EX % | Output tok/q | LLM s/q | Uncached prompt tok/q | Steps/q |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | o0 | 42.3 | 584.5 | 37.94 | 1257 | 6.66 |
| **baseline** | pooled | **42.3** (range 42.3–42.3) | 584.5 | 37.94 | 1257 | 6.66 |
| baseline_ngram | o0 | 44.0 | 594.9 | 26.55 | 1371 | 6.72 |
| **baseline_ngram** | pooled | **44.0** (range 44.0–44.0) | 594.9 | 26.55 | 1371 | 6.72 |
| combo_ngram | o0 | 50.0 | 295.6 | 13.23 | 564 | 3.66 |
| **combo_ngram** | pooled | **50.0** (range 50.0–50.0) | 295.6 | 13.23 | 564 | 3.66 |
| mem_ngram | o0 | 51.0 | 200.3 | 10.07 | 405 | 3.30 |
| **mem_ngram** | pooled | **51.0** (range 51.0–51.0) | 200.3 | 10.07 | 405 | 3.30 |
| ugt_ngram | o0 | 55.3 | 239.5 | 11.50 | 461 | 3.31 |
| **ugt_ngram** | pooled | **55.3** (range 55.3–55.3) | 239.5 | 11.50 | 461 | 3.31 |
| nothink_mem_ngram | o0 | 50.0 | 122.5 | 6.30 | 828 | 4.39 |
| **nothink_mem_ngram** | pooled | **50.0** (range 50.0–50.0) | 122.5 | 6.30 | 828 | 4.39 |

## Primary family (Holm over these five, α = 0.05)

| ID | Comparison | Estimate | 95% paired CI | Cluster CI | raw p | Holm p | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| H1-cost | nothink_mem_ngram vs baseline, saving ≥ 70% | LLM s 83.4% [82.2, 84.5]; tokens 79.0% [77.3, 80.6] | – | – | 0.0001 | 0.0004 | Confirmed |
| H1-acc | nothink_mem_ngram vs baseline, EX (margin −3) | +7.7 pts | [+2.0, +13.7] | [+2.2, +13.7] | 0.0001 | 0.0004 | Confirmed |
| H2 | ugt_ngram vs baseline, EX | +13.0 pts | [+7.3, +18.7] | [+5.2, +21.3] | 1e-05 | 5e-05 | Confirmed (strong) |
| H3 | ugt_ngram vs mem_ngram, EX | +4.3 pts | [+0.3, +8.3] | [+0.0, +8.9] | 0.03011 | 0.06022 | Not confirmed (inconclusive) |
| H-equiv | nothink_mem_ngram vs combo_ngram, TOST ±5 | +0.0 pts | [-5.7, +5.7] | [-3.6, +4.2] | 0.0504 | 0.06022 | Not confirmed |

**H1 overall:** Confirmed.  H2 per-order Δ: +13.0.

## Per-order exact McNemar (Holm across these tests)

| ID | Order | first right only | second right only | p | Holm p |
| --- | --- | --- | --- | --- | --- |
| H1-acc | o0 | 52 | 29 | 0.014 | 0.042 |
| H2 | o0 | 60 | 21 | 1.694e-05 | 6.774e-05 |
| H3 | o0 | 27 | 14 | 0.05958 | 0.1192 |
| H-equiv | o0 | 39 | 39 | 1 | 1 |

## TOST at ±3 and ±5 (90% paired CI)

| Comparison | Δ EX | 90% CI | equivalent ±3 | equivalent ±5 |
| --- | --- | --- | --- | --- |
| nothink_mem_ngram vs baseline | +7.7 | [+2.7, +12.3] | no | no |
| ugt_ngram vs baseline | +13.0 | [+8.3, +17.7] | no | no |
| ugt_ngram vs mem_ngram | +4.3 | [+1.0, +7.7] | no | no |
| nothink_mem_ngram vs combo_ngram | +0.0 | [-5.0, +4.7] | no | no |
| mem_ngram vs combo_ngram | +1.0 | [-3.3, +5.3] | no | no |
| baseline_ngram vs baseline | +1.7 | [-1.0, +4.7] | no | yes |
| nothink_mem_ngram vs baseline_ngram | +6.0 | [+1.0, +10.7] | no | no |

## Secondary (pre-registered, CIs only; not used for headline claims)

**H4, step log-ratios of the order-pooled means** (fresh set; compare with the old-set CIs):

| Step | log-ratio LLM s [95% CI] | log-ratio tokens [95% CI] |
| --- | --- | --- |
| baseline → baseline_ngram | -0.357 [-0.411, -0.301] | +0.018 [-0.042, +0.075] |
| baseline_ngram → combo_ngram | -0.697 [-0.753, -0.642] | -0.699 [-0.784, -0.615] |
| combo_ngram → mem_ngram | -0.273 [-0.325, -0.221] | -0.389 [-0.466, -0.314] |
| mem_ngram → nothink_mem_ngram | -0.469 [-0.525, -0.413] | -0.492 [-0.573, -0.409] |
| baseline → nothink_mem_ngram | -1.796 [-1.866, -1.723] | -1.563 [-1.640, -1.483] |

- **H5** nothink_mem_ngram vs baseline_ngram, LLM s saving: 76.3% [75.1, 77.4] (target ≥ 70%)
- **H5** nothink_mem_ngram vs baseline_ngram, output tokens saving: 79.4% [77.8, 80.9] (target ≥ 70%)
- **H6** mem_ngram vs combo_ngram: EX +1.0 [-4.0, +6.0], output tokens -95.2 [-113.1, -77.6]
- **H7** nothink_mem_ngram vs combo_ngram, TOST ±3: not shown (90% CI [-5.0, +4.7])
- **H8** ugt_ngram vs baseline without card_games: +9.5 [+3.4, +15.2] (CI > 0). Share of the total gain by database:
    card_games 36%; student_club 15%; thrombosis_prediction 13%; california_schools 8%; financial 8%; superhero 8%; formula_1 8%; european_football_2 8%; toxicology 3%; debit_card_specializing 3%; codebase_community -8%
- **H9** baseline_ngram vs baseline: Δ +1.7, TOST ±3 not shown (90% CI [-1.0, +4.7])

Corrected-gold sensitivity (section 5) needs scripts/rescore_corrected_gold.py and the corrected BIRD release; not run here.
