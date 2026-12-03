# Handoff: final results from Ricky (Dec 3, 2026)

Branch `final-results`, based on `maintained-memory` at `208a676`. Nothing on `maintained-memory` was changed; merge when ready.
Every number below was recomputed from the per-question files in this branch (or in `results/v5`, `results/v6`), not copied from summaries.

## What is in this branch

| Path | What |
| --- | --- |
| `results/final_load_test/` | 14 load-test runs (scored.jsonl.gz, run_summary.json, config.json, board/metrics logs), `summary.md`, `RESULTS.md` |
| `results/v7/` | v7, all three orders: 6 configs × 3 orders (400 fresh questions each), `v7_report_all_orders.md` (the confirmatory frozen-analysis output), `v7_report_order0.md` (interim, order 0 only), `v7_analysis_dryrun_v5_v6.md` |
| `scripts/analysis/final/v7_analysis.py` | Frozen v7 analysis (preregistration §4–7), md5 `f2f87c569a96d0600454ea7d85e8955c`; dry-run map `v7_dryrun_map.json` |
| `scripts/analysis/final/load_test_analysis.py` | Load-test tables and paired CIs |
| `bird_meta/fresh_load.json` | The 628 load-test questions (parity-passing, not in `subset.json` or `fresh_v7.json`) |
| `scripts/make_fresh.py`, `scripts/run_final.sh`, `chtc/runs_load.txt`, `chtc/runs_load_controls.txt`, `scripts/run_extra_final.sh` | How the load test, controls and v7 were run |
| `scripts/run_concurrent.py`, `scripts/run_scope3.sh` (modified) | Per-question `started_at`/`finished_at`/`agent_id`; `TASKS` override |
| `docs/presentation_final/` | Hybrid deck for Dec 3 (17 slides) and its python-pptx build script |

## Results

### Single agent, 300 held-out questions (v5 + v6, verified from raw files)

| Setup | Accuracy | LLM s/q | Runs |
| --- | --- | --- | --- |
| Plain baseline | 43.6% | 37.5 | 3 orders |
| Baseline + n-gram | 44.0% | 26.6 | 1 |
| Workflow memory (published-style) | 42.3% | 19.4 | 1 |
| Semantic cache (published-style) | 49.3% | 13.1 | 1 |
| UGT + verified memory | 52.6% | 11.6 | 3 orders (55.3 / 50.3 / 52.0) |
| **No thinking + verified memory** | **52.6%** | **6.3** | 3 orders (50.0 / 54.0 / 53.7) |

No thinking vs plain baseline (3 orders): +9.0 points [+4.2, +13.9], −31 s/q. UGT vs no thinking: 0.0 [−4.0, +4.1], +5.3 s. No thinking vs workflow memory +10.2 [+4.8, +16.0]; vs semantic cache +3.2 [−2.0, +8.7].

### v7, all three orders (400 fresh questions; confirmatory, frozen analysis run once)

H1 confirmed: nothink_mem_ngram vs baseline −82.3% LLM s [81.3, 83.2] (35.8 → 6.3 s), −78.0% output tokens, +7.8 points [+3.8, +11.7] (44.3% → 52.2%); significant in each order separately (Holm-corrected McNemar). H2 confirmed: UGT +8.6 [+4.6, +12.5] vs baseline. H3 not confirmed: UGT vs mem_ngram +1.7 [−0.7, +4.1], so the UGT gain comes from the memory. H-equiv confirmed at ±5: nothink vs combo +1.5 [−1.9, +4.8]. n-gram decoding alone: −1.0 points, equivalent at ±3. Full tables in `results/v7/v7_report_all_orders.md`; the interim order-0 report is kept in `results/v7/v7_report_order0.md`.

### Load test (628 never-used questions, 8 agents per database)

| Agents | Throughput, shared vs none (steady state) | Accuracy |
| --- | --- | --- |
| 16 | 21.6 vs 17.2 q/min (+26%) | +9.2 [+5.7, +12.9] |
| 32 | 38.0 vs 23.7 (+60%) | +10.0 [+6.2, +13.7] |
| 64 (3 runs each) | 63.1 vs 35.3 (+79%; +74% to +82% per pair) | +9.1 [+6.1, +12.2] |

Controls at 64 agents: private memory with the same strict check 46.0%, 51.0 q/min → sharing +3.3 points [+0.6, +6.1] and +24% throughput. Immediate publishing +2.8 points [+0.3, +5.3] but −9% throughput (cache hits 90% → 78%). Check off: +6% throughput, −1.7 points (n.s.) with no planted false facts. 66% of proposed facts were false (92% of "does not exist", 62% of joins). See `results/final_load_test/RESULTS.md`.

## Still running (my GPU VM)

- VM `cs839-l4b`, Spot g2-standard-4 (L4), us-central1-a, project `cs-839-next-gen-data-systems`. Spot was reclaimed several times; a Cloud Shell watchdog restarts it and an `@reboot` crontab line restarts the queues; finished questions and runs are skipped.
- v7 orders 1 and 2 finished on Dec 3 (04:42 UTC) and are in `results/v7/`. The remaining load-test controls are in `results/final_load_test/`.
- Still running: a second run of the Idea 1 transactional-memory conditions (`chtc/runs_v8_txn.txt`), results in `~/work/runs_v8_txn` on that VM.

## For the talk

- Deck: `docs/presentation_final/CS839_Final_Deck_v4_hybrid.pptx` = our final deck + two of Srimathi's slides (verified memory / n-gram mechanism; verified sharing under false facts).
- Slide 11 uses Srimathi's s6 numbers (off 99/99 admitted, basic 58/126, strict 47/125; 52.3 / 52.3 / 53.2%; 23.6 / 30.8 / 24.5 s). Please push `runs_s6` or confirm these come straight from the run summaries.
- Database share of agent time: say "about 0.1%" (99.9% of time is in the LLM); the older 0.13% figure should not appear next to it.
- Left out of the main talk because results were not in: controller, fast paths, reasoning graph, speculative reuse, transactional memory, scheduling. They are on the "next" slide.

## Open items for the Dec 9 report

1. Done: v7 confirmatory analysis on all three orders (`results/v7/v7_report_all_orders.md`, frozen script md5 `f2f87c569a96d0600454ea7d85e8955c`, unchanged).
2. Corrected-gold rescoring of v7 (preregistration §5).
3. Second run of the Idea 1 conditions, once the VM finishes.
4. Cleanup on GCP afterwards: snapshot `cs839-l4b-snap`, machine image `cs839-l4-image`, and the stopped VM `cs839-l4` cost storage.
