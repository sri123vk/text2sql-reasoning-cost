# v7 frozen analysis report

Orders used: o0 (1 of 1); questions: 400 (union 400; 0 not present in every run)

- baseline: runs_v7/v7_baseline_o0 (errors.jsonl: 0)
- baseline_ngram: runs_v7/v7_baseline_ngram_o0 (errors.jsonl: 0)
- combo_ngram: runs_v7/v7_combo_ngram_o0 (errors.jsonl: 0)
- mem_ngram: runs_v7/v7_mem_ngram_o0 (errors.jsonl: 0)
- ugt_ngram: runs_v7/v7_ugt_ngram_o0 (errors.jsonl: 0)
- nothink_mem_ngram: runs_v7/v7_nothink_mem_ngram_o0 (errors.jsonl: 0)

## All runs (per order and order-pooled)

| Config | Order | EX % | Output tok/q | LLM s/q | Uncached prompt tok/q | Steps/q |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | o0 | 44.5 | 554.9 | 35.77 | 1111 | 6.36 |
| **baseline** | pooled | **44.5** (range 44.5–44.5) | 554.9 | 35.77 | 1111 | 6.36 |
| baseline_ngram | o0 | 42.8 | 562.9 | 25.36 | 1089 | 6.33 |
| **baseline_ngram** | pooled | **42.8** (range 42.8–42.8) | 562.9 | 25.36 | 1089 | 6.33 |
| combo_ngram | o0 | 50.0 | 291.6 | 13.28 | 591 | 3.70 |
| **combo_ngram** | pooled | **50.0** (range 50.0–50.0) | 291.6 | 13.28 | 591 | 3.70 |
| mem_ngram | o0 | 51.7 | 201.8 | 10.32 | 425 | 3.26 |
| **mem_ngram** | pooled | **51.7** (range 51.7–51.7) | 201.8 | 10.32 | 425 | 3.26 |
| ugt_ngram | o0 | 53.0 | 248.2 | 11.84 | 458 | 3.37 |
| **ugt_ngram** | pooled | **53.0** (range 53.0–53.0) | 248.2 | 11.84 | 458 | 3.37 |
| nothink_mem_ngram | o0 | 51.7 | 122.8 | 6.48 | 845 | 4.38 |
| **nothink_mem_ngram** | pooled | **51.7** (range 51.7–51.7) | 122.8 | 6.48 | 845 | 4.38 |

## Primary family (Holm over these five, α = 0.05)

| ID | Comparison | Estimate | 95% paired CI | Cluster CI | raw p | Holm p | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- |
| H1-cost | nothink_mem_ngram vs baseline, saving ≥ 70% | LLM s 81.9% [80.7, 83.0]; tokens 77.9% [76.0, 79.5] | – | – | 0.0001 | 0.0005 | Confirmed |
| H1-acc | nothink_mem_ngram vs baseline, EX (margin −3) | +7.2 pts | [+2.8, +11.8] | [+3.6, +11.1] | 0.0001 | 0.0005 | Confirmed |
| H2 | ugt_ngram vs baseline, EX | +8.5 pts | [+3.5, +13.2] | [+5.8, +12.4] | 0.0005 | 0.0015 | Confirmed (strong) |
| H3 | ugt_ngram vs mem_ngram, EX | +1.2 pts | [-2.0, +4.8] | [-1.7, +4.2] | 0.2847 | 0.2847 | Not confirmed (inconclusive) |
| H-equiv | nothink_mem_ngram vs combo_ngram, TOST ±5 | +1.8 pts | [-2.8, +6.2] | [-2.9, +5.9] | 0.0851 | 0.1702 | Not confirmed |

**H1 overall:** Confirmed.  H2 per-order Δ: +8.5.

## Per-order exact McNemar (Holm across these tests)

| ID | Order | first right only | second right only | p | Holm p |
| --- | --- | --- | --- | --- | --- |
| H1-acc | o0 | 57 | 28 | 0.002195 | 0.006585 |
| H2 | o0 | 68 | 34 | 0.0009865 | 0.003946 |
| H3 | o0 | 27 | 22 | 0.5682 | 1 |
| H-equiv | o0 | 45 | 38 | 0.5104 | 1 |

## TOST at ±3 and ±5 (90% paired CI)

| Comparison | Δ EX | 90% CI | equivalent ±3 | equivalent ±5 |
| --- | --- | --- | --- | --- |
| nothink_mem_ngram vs baseline | +7.2 | [+3.5, +11.0] | no | no |
| ugt_ngram vs baseline | +8.5 | [+4.5, +12.5] | no | no |
| ugt_ngram vs mem_ngram | +1.2 | [-1.5, +4.2] | no | yes |
| nothink_mem_ngram vs combo_ngram | +1.8 | [-2.0, +5.5] | no | no |
| mem_ngram vs combo_ngram | +1.8 | [-2.0, +5.5] | no | no |
| baseline_ngram vs baseline | -1.8 | [-4.2, +0.8] | no | yes |
| nothink_mem_ngram vs baseline_ngram | +9.0 | [+5.2, +12.8] | no | no |

## Secondary (pre-registered, CIs only; not used for headline claims)

**H4, step log-ratios of the order-pooled means** (fresh set; compare with the old-set CIs):

| Step | log-ratio LLM s [95% CI] | log-ratio tokens [95% CI] |
| --- | --- | --- |
| baseline → baseline_ngram | -0.344 [-0.398, -0.288] | +0.014 [-0.051, +0.090] |
| baseline_ngram → combo_ngram | -0.647 [-0.698, -0.598] | -0.658 [-0.741, -0.577] |
| combo_ngram → mem_ngram | -0.252 [-0.301, -0.204] | -0.368 [-0.436, -0.302] |
| mem_ngram → nothink_mem_ngram | -0.466 [-0.517, -0.414] | -0.497 [-0.573, -0.418] |
| baseline → nothink_mem_ngram | -1.709 [-1.772, -1.645] | -1.508 [-1.585, -1.428] |

- **H5** nothink_mem_ngram vs baseline_ngram, LLM s saving: 74.5% [73.1, 75.8] (target ≥ 70%)
- **H5** nothink_mem_ngram vs baseline_ngram, output tokens saving: 78.2% [76.1, 80.1] (target ≥ 70%)
- **H6** mem_ngram vs combo_ngram: EX +1.8 [-2.5, +6.0], output tokens -89.8 [-105.8, -74.2]
- **H7** nothink_mem_ngram vs combo_ngram, TOST ±3: not shown (90% CI [-2.0, +5.5])
- **H8** ugt_ngram vs baseline without card_games: +8.9 [+3.7, +14.0] (CI > 0). Share of the total gain by database:
    financial 21%; superhero 15%; debit_card_specializing 12%; toxicology 9%; card_games 9%; thrombosis_prediction 9%; codebase_community 6%; formula_1 6%; european_football_2 6%; student_club 6%; california_schools 3%
- **H9** baseline_ngram vs baseline: Δ -1.8, TOST ±3 not shown (90% CI [-4.2, +0.8])

Corrected-gold sensitivity (section 5) needs scripts/rescore_corrected_gold.py and the corrected BIRD release; not run here.

## Session notes (preregistration section 9)

- Interim analysis: order 0 only (orders 1 and 2 running). Confirmatory claims wait for all three orders (section 7).
- Analysis code: v7_analysis.py, md5 f2f87c569a96d0600454ea7d85e8955c, frozen and dry-run on v5/v6 data before any v7 output was read; this report is its first and only run on v7 order 0.
- Code revision on the VM: 1f5df0c+load-test. It differs from 1f5df0c only in scripts/run_concurrent.py, scripts/run_scope3.sh, scripts/make_fresh.py, scripts/run_final.sh, chtc/runs_load.txt and REVISION; nothing in rr/ or scripts/run_agent.py.
- Inputs: md5 fresh_v7.json a83b13196d382e304cf5b7cfb091d703, taus.json 8b8771c710d6bc894c45a341a740122b, runs_v7_fresh.txt 84c21def209c2e637261dd13dc9ff818 (all match section 3).
- The GPU was a Spot L4 (g2-standard-4, us-central1-a). Google reclaimed it several times during the session; each run resumed from its last finished question (run_all.sh skips finished questions). No run was re-launched from scratch; errors.jsonl is empty for all six runs.
- Corrected-gold rescoring not yet run.
