# Audit and Roadmap: from the v6 Run to the Course Report (Dec 9) and a Workshop Paper

*Senior-advisor audit of the `maintained-memory` branch, written 2026-12-01 while v6 runs on the L4.
Scope of the audit: README, HANDOFF, results.md (v3, v4, v5 and the v4 review), docs/research_plan.md,
literature_gaps.md, reasoning_reuse_survey.md, failure_taxonomy.md, reuse_taxonomy.md, ARTIFACT_README.md,
results/analysis/REPORT.md and its sub-reports (warehouse, learned_stop, failure_taxonomy),
chtc/runs_v6.txt and runs_s6.txt, the code in rr/ and scripts/, plus a per-database re-tabulation of
`final_data/per_question.csv` done for this audit. Every number below comes from those files unless
marked otherwise. No GPU was used and nothing was committed.*

---

## 0. Summary

1. **The cost result holds up.** A training-free stack cuts decoded tokens per question from 584 to 122
   (−79%). It cuts LLM seconds from 37.9 to 6.3 (−83%), with no detectable accuracy loss. Its parts are
   no thoughts, verified per-database facts in the cached prompt prefix, loop stop and n-gram decoding.
   The token cut does not depend on the engine. The time savings are 10–20× the noise floor.
2. **The accuracy result is promising but fragile.** `v5_ugt_ngram` gains +13.0 points, and it is the
   only gain that survives Holm. But it ran once, on the 300 held-out questions that three rounds of
   mechanism design (v3 → v4 → v5) have already seen. About a third of the gain comes from one database
   (card_games: 25/37 vs 11–14/37 for the three baseline orders). It is also a whole-configuration gain:
   against the matched memory configuration, UGT adds only +4.3 [+0.3, +8.7], which does not survive
   Holm.
3. **The DB-systems contribution is the most novel and the least complete.** Reused reasoning is treated
   like a materialized view: verify it, maintain it, then share it. The parts are evaluated one at a
   time, but never together:
   - verification (v5) was never combined with maintenance (v4 evo runs);
   - maintenance has one run per policy, on unverified memory;
   - concurrent sharing is a 3-database pilot whose raw outputs are not in the repository.
4. **The professor's two foci split unevenly.** "Reduce agent thinking time" is strongly covered.
   "Share reasoning across agents" is the weakest part of the evidence. The honest framing:
   - Every question already starts a fresh agent, so per-database memory is reasoning shared across
     agent sessions over time. This is strongly supported.
   - Concurrent sharing adds little on top of that: +15% of derivations in simulation, −13% LLM time in
     the pilot.
   - Its real problem is consistency, i.e. false and stale facts spreading. The s6 injection runs test
     exactly that.
5. **The single most valuable new experiment is a pre-registered confirmatory run on fresh questions.**
   There are about 1,028 BIRD dev questions that pass the parity check and were never used. A 400-question
   fresh set × 5 configurations costs about 3 L4-hours (≈ $2.10). It removes the strongest objection
   (adaptive reuse of the held-out set) before any reviewer raises it.
6. **Plan.** The course report should be built from v3–v6 plus one small v7 session (Dec 2–3, ≈ $5).
   The workshop paper is a separate phase (Dec 10 → Feb/March 2027). It needs:
   - a second model, preferably a native thinking model such as Qwen3-8B;
   - verified and maintained memory as one system;
   - the fresh-set confirmation at full size;
   - a same-code scope-3 study.

---

## 1. What the project has established: claims ranked by strength

Legend: **Solid** = effect far outside the measured noise, survives the strongest test available, with no
obvious confound. **Moderate** = real but with one material caveat. **Weak** = suggestive only (single run,
post-hoc subset, pilot, or missing raw data). **Not established** = claimed somewhere in the docs but
not supported by data in the repo.

### 1.1 Solid

| # | Claim | Evidence | Caveat to state |
|---|---|---|---|
| S1 | The agent's cost is LLM decoding, not the database. DB time is 0.13% of LLM+DB time. Latency per call ≈ 63 ms × output tokens (R² 0.98 across 36 non-speculative runs). One output token costs as much as about 150–300 uncached prompt tokens. | REPORT §1 latency fit; scope3_runbook §1 | Specific to a 7B model on one L4 with vLLM 0.31. The ratio will differ on API models and larger GPUs, but the direction will not. |
| S2 | A large share of a baseline's work repeats earlier work: 64% of output tokens are Thought text; 19% of steps repeat an earlier action exactly; 91% of exploration-fact derivations re-derive a fact an earlier question on the same DB already found. | REPORT §4, identical across v3/v4/v5 baselines | Role and fact labels are regex heuristics. The README protocol requires a 30-step hand check, and results.md still says "TBD / 30" (see §3.1 W1). |
| S3 | Prefix caching cuts LLM time 30% (55.1 → 38.3 s) and uncached prompt tokens 87% | v3 baseline vs baseline_nopc, CI [−20.0, −13.7] s | This is an engine feature; credit it as the substrate, not as a contribution. |
| S4 | The cost reductions stack. In output tokens/q, which does not depend on the engine: baseline 584 → combo 296 → verified memory 200 → UGT 239 → no thoughts 122. In LLM s/q: 37.9 → 13.2 → 10.1 → 11.5 → 6.3. All CIs are far from 0. | v5 compare tables; REPORT §1–2 | LLM s is summed per-call latency at 8-way batching, not wall clock. Part of the time saving is n-gram speculation (1.41× at batch 8). Against an engine-matched baseline (`v4_baseline_ngram`, 25.8 s) the no-thought stack saves −76%, not −83%. Report both, and lead with tokens. |
| S5 | Removing or shortening free-form thoughts has no detectable accuracy cost. short_thoughts −0.3 [−6, +5]; no_thoughts +1.0 [−4, +6]; nothink_mem vs combo +0.0. | REPORT §3 elasticity, §5 | "No detectable change", not "unchanged": TOST at ±3 fails. A ±5 margin passes for several. This is a 7B coder model without native thinking; it may not transfer to reasoning models. |
| S6 | Unverified join facts poison answers. Verification removes the class. `badges.UserId = users.AccountId` was shown on 35 held-out questions per combo run, and every answer that used it was wrong (6/6, 4/4, 4/4). Poisoned-join wrong answers fall from 13–19 per run to 0 in `db_memory_v5` runs. | failure_taxonomy §3.1, reuse.csv | The "0" is partly by construction: the v5 check is also the label's ground truth. The badges join is the clean case; the 13–19 count is an upper bound. |
| S7 | Echoing earlier trajectories into the prompt hurts, and the mechanism is identified: the model copies the echo's compressed action format. Two-action replies make up 47% of steps vs 0% without echo, and they cause 56 of 72 paired losses. | failure_taxonomy §3.3; Holm p = 0.011 vs combo | A clean, well-explained negative result. Keep it. |

### 1.2 Moderate

| # | Claim | Evidence | Material caveat |
|---|---|---|---|
| M1 | Memory maintained under database change saves time; memory that is never updated saves none. refresh −8.5 s [−12.2, −5.0] vs no memory; stale +2.8 s; ~10 ms per change; 0 dependency-stale and 0 content-invalid facts shown under every maintained policy. | REPORT §6; compare_evolving.md | (i) One run per policy, one order. (ii) The memory under maintenance is the **unverified v3/v4 memory** (`MaintainedMemory` subclasses `DBMemory`, not `DBMemoryV5`): evo_refresh has 24 poisoned-join wrong answers. (iii) Changes are *announced* through `on_change`; silent drift is untested. (iv) The change stream is synthetic: 96 meaning-preserving changes. (v) No evidence hints, so accuracy is low (25–32%). |
| M2 | Cross-question memory pays for itself by question 1–3 of a database. | REPORT §1 break-even | Mean over 11 databases. The median database needs question 2–6. Each curve is one run. |
| M3 | Without BIRD evidence, memory raises EX +7.3 [+1.7, +12.7]; the cluster CI [+3.2, +11.6] holds. | v3 db_memory_noev | Fails Holm (p = 1.0 corrected) and is a single run. The cluster CI is encouraging. Phrase it as "consistent with", not "shows". |
| M4 | The cheapest configuration (`v5_nothink_mem_ngram`) is as accurate as combo: 50.0 vs 50.0, flips +39/−39. | v5 compare_vs_combo_ngram | One order. v6 adds o1/o2. |
| M5 | Learned memory beats a cached full-schema prefix after about 7 questions, on both time and accuracy (v5_schema_combo_ngram 14.4 s, 47.7%). | REPORT §1; v5 tables | The accuracy part is n.s. (−2.3 vs combo). The time part is solid (+1.20 s [+0.53, +1.88]). |
| M6 | Warehouse cost: at BIRD scale the warehouse is noise. At 1000× data, BigQuery is 61–99% of the bill, and memory is the mechanism that saves on both sides. | warehouse/REPORT.md | Fully simulated (logical bytes, no pruning). The noise floor is ±9 $/1k, so most per-mechanism deltas sit inside it. This is a model, not a measurement. Present it as such. |

### 1.3 Weak

| # | Claim | Why weak |
|---|---|---|
| W-a | UGT + verified memory raises accuracy +13.0 (Holm p = 0.0016; cluster CI [+5.4, +21.5]) | (1) **Single order.** (2) **The held-out set is adaptively reused:** v4 thresholds were motivated by held-out v3 traces, and the v5 configurations were chosen after seeing v3/v4 held-out results. Holm controls the 98 tests that were run, not the forking paths that produced the candidates. (3) **Concentration:** card_games contributes about +12 of the +35 questions over the 3-order baseline mean; codebase_community goes the other way (−3). (4) **Attribution:** vs `v5_mem_ngram` (same memory, submit_gate instead of UGT) the gain is +4.3 [+0.3, +8.7], n.s. after Holm. Against the best baseline order (45.3%) the gain is +10.0. |
| W-b | A shared board cuts LLM time 13% vs private memory (8 agents) | A pilot on 3 databases (109 questions), one run, no wall-time gain. **The raw outputs and summary are not in the repo** (no `results/scope3*`; the number appears only in research_plan.md, reuse_taxonomy.md and the Dec 3 deck). As things stand it cannot be reproduced or cited from the artifact. |
| W-c | 86% of "does not exist" facts proposed to the board were false | Same provenance problem as W-b. Also easy to confuse with the v2 finding "44 of 75 memory failure notes were false" (59%). Keep the two numbers separate and say which store each comes from. |
| W-d | Stale memory lowers accuracy: 25.2% vs 31.9% on exposed questions (p = 0.017) | The subset is post-hoc (questions where evo_stale showed an invalid fact), the test is uncorrected, and there is one run. Against no memory, stale memory is *not* worse (25.3 vs 27.0 overall; 25.2 vs 27.4 on the exposed set, p = 0.55). The defensible statement: **stale memory forfeits the benefit of memory** (time and accuracy) **and roughly doubles non-convergence** (46 no-answer questions vs 21 without memory and 12 with refresh). It does not make the agent worse than having no memory at all. |
| W-e | Learned stopping adds savings on top of LoopStop (+4.8 points of savings at −0.24 accuracy) | Offline replay only. It does not beat LoopStop alone at equal loss. Appendix material. |
| W-f | Interpretive memory with a trust gate, single-flight, Reflexion/ReasoningBank baselines, Zipf workload | Code and unit tests only; **no GPU run yet**. Single-flight saves DB time only (its own docstring says so), so it is irrelevant to the thinking-time story. |

### 1.4 Not established and should not be claimed

- **"Accuracy unchanged" for any mechanism.** Only 3 of 98 comparisons pass TOST at ±3, all of them
  lossless-by-design variants of combo. Use "no detectable change [CI]".
- **"First measurement of maintained vs. stale reasoning memory"** (literature_gaps §1.2). Plausible, but
  most of the closest work (PACMI, Tether, Invalidation Contracts, Planfence) is 2026 arXiv. Before
  submission, re-check each citation flagged [S] and run a fresh search. Write "to our knowledge, the
  first … on a database change stream with cost accounting".
- **Any latency claim in seconds a user would feel.** Until the v6 `w1_*` runs land, every "s/q" is
  summed per-call latency under 8-way batching.

### 1.5 Internal inconsistencies to fix before anything is submitted

| Item | Where | Fix |
|---|---|---|
| "91.5% re-derived" vs "91%" vs "41.0% of all steps re-derive" | literature_gaps, research_plan vs REPORT §4 vs midpoint report | These are different denominators: fact derivations vs all steps. Use the REPORT §4 definition and name the denominator every time. |
| "Thoughts ≈ 73% of output" vs "64%" | results.md v3, literature_gaps vs REPORT §4 | 64% is counted with the tokenizer. Use 64% and drop 73%. |
| combo "−52%" (v3) vs "−50%" (v4 deck) | results.md vs Dec 3 deck | Different runs (v3 18.4 s vs v4 18.9 s). Quote one, with its version. |
| "−75%" (v4_best_ngram) vs "−83%" (v5) | deck vs HANDOFF | Use v5. Mention v4_best only in the history. |
| results.md RQ1 section still shows `TBD` | results.md lines 41–48 | Fill it from REPORT §4 or delete it. A TBD in the final artifact is a red flag. |
| README describes the midpoint state ("Scope 3 comes after the midpoint"; layout lacks v4–v6 modules) | README.md | Rewrite to point to ARTIFACT_README. |
| Scope-3 numbers without data | research_plan C5, reuse_taxonomy, deck | Recover `runs_scope3/` from the `rr-v5-final` snapshot or the original VM disk into `results/scope3/`, or re-run (v7 item B). |

---

## 2. The strongest paper story

### 2.1 Recommended single story

**Reusable agent reasoning is cheap to use but must be managed like a materialized view.** In a
text-to-SQL agent almost all cost is decoding. Most decoding re-derives database facts that earlier
agent sessions already found, or narrates thoughts that do not buy accuracy. Storing those facts once
lets the agent stop thinking out loud: placed in the cached prompt prefix, the store is effectively an
append-only view shared by every later session on the database. That cuts decoded tokens by about 80%
with no detectable accuracy loss.

But reused reasoning fails in exactly the ways an unmanaged view fails, and each failure is measured
here:
- facts that were never checked (poisoned joins);
- facts that are no longer true (stale after changes);
- a view that leaks the wrong representation (echoed trajectories change the reader's output format).

Each failure has a classical database remedy:
- **integrity checks** (key-join verification);
- **dependency-tracked incremental maintenance** (refresh at about 10 ms per change);
- **materializing facts rather than raw logs.**

Sharing across concurrent agents is the remaining case. Its marginal hit rate is small once
per-database memory exists, and its main risk is consistency.

Why this is the strongest story:
- it uses the solid results (S1–S7) as the backbone;
- the fragile accuracy result becomes a secondary finding rather than the headline;
- it is the most database-flavoured framing, which suits a DB course and DB workshops;
- it answers both of the professor's foci: thinking time, and reasoning shared across agent sessions.

**Recommended title** (formal, one choice): *Reducing Reasoning Cost in Text-to-SQL Agents by Reusing
Verified and Incrementally Maintained Database Facts*

**Alternative stories, considered and rejected:**
- **"A −83% thinking-time stack."** Too dependent on engine features (prefix caching, n-gram decoding)
  and on prior mechanisms (short CoT; UGT is close to STEPGATE and CogRouter). A reviewer will call it
  "engineering a stack".
- **"UGT raises accuracy +13."** One run on a reused held-out set. If v6 or the fresh set does not
  reproduce it, the paper collapses.
- **"Concurrent reasoning market."** The data say it is second-order (+15% simulated), and the pilot is
  not in the repo.

### 2.2 Contribution list (what the paper can promise if v6 and v7 behave)

1. **Characterization (C1).** Where a ReAct text-to-SQL agent's cost goes:
   - decoding dominates (63 ms/token, R² 0.98);
   - 64% of output is Thought text;
   - 91% of exploration-fact derivations repeat a fact found by an earlier session on the same
     database;
   - simulated concurrent sharing would cover only a further 15%.
2. **Abstraction.** Agent-derived database facts as views. Each has:
   - a defining probe query;
   - dependency keys;
   - a check before use;
   - a validity state with refresh, invalidate or flush.

   The store is laid out as an append-only cached prompt prefix. The analogy table is
   reuse_taxonomy.md §3, including where the analogy breaks.
3. **Thinking-time reduction on top of verified facts.**
   - No thoughts plus verified memory: −79% output tokens (−83% LLM s; −76% against an engine-matched
     baseline), at no detectable accuracy loss across three question orders (pending v6).
   - Uncertainty-gated thinking is the accurate operating point. Its accuracy claim is conditional on
     v6 and the fresh set; see §5.
4. **Maintenance under database change.**
   - Incremental refresh keeps 0 invalid facts in view at about 10 ms per change, and saves
     8.5 s/question.
   - Never-updated memory forfeits the whole saving and doubles non-convergence.
   - Granularity: column vs table (v6).
5. **Failure taxonomy of reuse.** Poisoned joins, stale facts and format anchoring, each with counts
   and a remedy that removes it in the data. The residual errors (join path, over-selection) are the
   same with and without reuse.
6. **Full cost accounting.** $/1k questions, break-even by question position, and the two-sided
   LLM + warehouse model with its crossover scale (6–645×, median 34×). Plus negative results, each
   with its cause:
   - submit_draft: prompt-logprob requests bypass the prefix cache;
   - branch_on_error;
   - plan_cache;
   - typed thoughts;
   - tool speculation (tools are 0.1% of time).
7. **(Secondary) Concurrent sharing.** A verified shared board. False-fact injection with three
   verification levels (s6). Sharing is second-order once private memory exists.

---

## 3. What is missing

Effort is in person-hours (h). GPU cost assumes one L4 at $0.71/h:
- a 398-question run without speculation takes about 0.8 h;
- with n-gram decoding, about 0.3–0.5 h;
- a scope-3 condition takes about 10–15 min.

GPU money is **not** the binding constraint. Calendar time, L4 availability (stockouts 11/25–11/29) and
analysis/writing hours are.

### 3.1 For the course final report (due Dec 9)

**P0: must have.**

| ID | Item | Type | Effort | GPU | Notes |
|---|---|---|---|---|---|
| R1 | Ingest v6 + s6: copy to `results/v6`, `results/s6`; extend `make_all.py`, `failure_taxonomy.py` and `compare_runs` to v6 | analysis | 4 h | 0 | v6 lands about 07:00 UTC Dec 2 (01:00 CST). Check the queue log for crashes first. |
| R2 | Pooled 3-order estimates for baseline, nothink_mem, ugt (and combo ×2). Use per-question mean correctness, paired bootstrap clustered by DB, and McNemar per order. Report mean and range across orders. | analysis | 3 h | 0 | Replaces every single-run headline. Use the decision rules in §5.1, written down **before** opening v6. |
| R3 | A small confirmatory family to replace "Holm over 98": 4–5 primary hypotheses (§5.1), Holm within that family, the rest labelled exploratory | analysis + writing | 2 h | 0 | The 98-test family is itself post-hoc. A primary family is easier to defend. |
| R4 | Stacking/ablation figure (waterfall): baseline → +ngram → +short → +loop → +mem → full combo, from v6 singles and pairs (same code), in output tokens and LLM s; plus a Shapley-style split of the combo's saving | figure | 3 h | 0 | v6 group 2 makes this possible. Note: full combo is the v5 run (cross-version, same harness). |
| R5 | Scope-3 data: recover the pilot (`runs_scope3/summary.md` + run folders) from the `rr-v5-final` snapshot, or re-run (v7-B). Then one table: none / private / shared / shared+injection × verify off/on/strict. | data + analysis | 2 h (recover) | 0–0.5 h | Without it, the professor's second focus rests on an unreproducible number. |
| R6 | Hand-check 30 role labels and 20 poisoned-join labels; report the agreement | validation | 2 h | 0 | The README protocol requires it, and results.md promises it. Cheap credibility. |
| R7 | Fix every inconsistency in §1.5 | writing | 1.5 h | 0 | |
| R8 | Write the report (outline in §6) | writing | 25–30 h for two people | 0 | Start the skeleton Dec 2, before v6 analysis finishes. |
| R9 | Threats to validity section: adaptive held-out reuse, batch-dependent latency, single 7B model, BIRD only, heuristic labels, synthetic change stream, simulated warehouse | writing | 2 h | 0 | Better we say it than the grader. |

**P1: strongly recommended (one v7 session, Dec 2 evening → Dec 3).**

| ID | Item | Effort | GPU | Why |
|---|---|---|---|---|
| R10 = v7-A | **Pre-registered fresh-set confirmation.** Build a 400-question stratified subset from the ~1,028 parity-passing questions not in `subset.json` (add `--exclude bird_meta/subset.json` to `make_subset.py`, ~10 lines; keep BIRD order within each DB). Run `f_baseline`, `f_baseline_ngram`, `f_combo_ngram`, `f_nothink_mem_ngram`, `f_ugt_ngram`, with UGT taus from the existing design calibration. Commit the run list and hypotheses before launching. | 2 h dev + mock test | ~3 h ≈ $2.10 | Removes the held-out-reuse objection. If UGT reproduces, the accuracy claim becomes strong; if not, we find out before a reviewer does. |
| R11 = v7-B | Same-code scope-3 references: `s7_none_n8`, `s7_private_n8`, `s7_shared_on_n8` on the s6 databases | 0.5 h | ~0.75 h ≈ $0.55 | Without these, s6 (all shared-board variants) has no same-code "none/private" comparison. |
| R12 = v7-C | `learned_stop` live run (`v7_combo_learnedstop_ngram`) vs v5_combo_ngram | 0.5 h | ~0.4 h ≈ $0.30 | Turns W-e from replay into a live result, or a clean negative one. Optional. |

Total v7 is about 4.2 GPU-h, roughly $3–5 with VM overhead. Launch on the same VM (`rr-v4`, driver fixed,
kernel held). Mock-test every new run line first, as was done for v6.

**P2: only if time allows before Dec 9.**
- Warehouse section condensed to one figure (`scale_sweep.png`) plus the crossover table. About 2 h.
- Learned-stop appendix. About 1 h.
- An architecture figure: the fact lifecycle (probe → verify → materialize in prefix → dependency keys
  → change → refresh/invalidate → served). About 2 h. It is the paper's Figure 1; worth doing if R8 is
  on track.

**Do not do for the course report:** Spider 2.0, a second model, interpretive-memory runs, G1/G2/G3
from literature_gaps. These are workshop-phase items, and starting them now risks the Dec 9 deadline.

### 3.2 For a workshop paper (Feb–March 2027)

**P0: what reviewers will ask for first.**

| ID | Item | Effort | GPU | Why |
|---|---|---|---|---|
| WS1 | **Verified and maintained memory as one system.** Port `MaintainedMemory` onto `DBMemoryV5`: dependency keys for key-join facts, example-value facts and column-location facts. Re-run evo on the same code: nomem, stale, refresh (column), refresh (table), invalidate, × 2 orders. | 1.5 days dev + tests | ~8 runs ≈ 6 h ≈ $4.30 | The thesis is "verify + maintain". Today the two halves come from different code versions, and the maintained memory is the poisoned one (24 poisoned-join wrong answers in evo_refresh). |
| WS2 | **Second model**, preferably one that thinks natively: Qwen3-8B, thinking on/off, bf16 on L4 at max-model-len ~16k. Runs: baseline, combo_ngram, nothink_mem_ngram, ugt_ngram, plus thinking-on baseline. A cheap generality check instead or as well: Qwen2.5-Coder-3B. | 1–2 days (parser for `<think>`, template) | 6–8 runs ≈ 5–7 h ≈ $5 | The obvious objection to "thoughts don't buy accuracy" is "that's a 2024 coder model". A thinking model is where thinking-time reduction matters most in 2027. |
| WS3 | **Full fresh-set confirmation**: all ~1,028 unused questions × {baseline, nothink_mem_ngram, ugt_ngram} × 2 orders | 0.5 day | ~10–12 h ≈ $8 | Tighter CIs (n ≈ 1,000, so ±3 pt CIs). Questions per database roughly triple, which tests the "benefit grows with position" hypothesis (H3) properly. |
| WS4 | **Scope-3 consistency study (G3, reduced).** 8 agents; change rate ∈ {0, low, high}; board with invalidation on/off; verify on/strict. Metrics: hit rate, stale facts served per 10k, LLM s, EX. | 1–2 days dev (board invalidation hook) | ~3 h ≈ $2 | Gives the "shared safely" claim real evidence. Without it, scope 3 should be a short discussion section. |
| WS5 | Silent-drift audit (part of G1): apply changes without `on_change`, plus a sampled re-check of served facts | 1 day | 2 runs ≈ $1 | Answers "what if changes are not announced?" Cheap and DB-flavoured. |
| WS6 | Related-work verification: open every [S] citation; re-search for late-2026 work on agent-memory invalidation and text-to-SQL memory | 1 day | 0 | Many neighbours are 2026 arXiv preprints. Novelty claims depend on them. |

**P1.**
- A second workload. Cheapest is BIRD *train* databases (same loader, about 10 DBs × 30 questions).
  Better is the SQLite subset of Spider 2.0-Lite (wide schemas, where memory vs full-schema matters
  most). 1–3 days, about $2.
- Zipf repeated-question workload (`make_zipf_workload.py` exists) with semantic cache vs fact memory:
  on BIRD's non-repeating questions the semantic cache will almost certainly have no hits. About
  0.5 day, $1.
- Interpretive memory with a trust gate: 1–2 runs, $1. Only if WS1–WS4 are done. It addresses the
  join-path residual (the largest error class).
- An API model with prompt caching. This needs budget for API spend; the token-priced view already
  exists, so skip unless funded.

**Writing and figures for the workshop.** 6–8 pages, so cut hard:
- Fig 1: fact lifecycle (the view analogy);
- Fig 2: where cost goes (roles + repetition);
- Fig 3: Pareto (EX vs output tokens, with 3-order whiskers);
- Fig 4: evo (time and stale exposure by policy);
- Table 1: headline configurations across 2 models;
- Table 2: failure taxonomy with remedies;
- Table 3: negative results.

Warehouse and learned-stop go to an appendix or the artifact.

---

## 4. Day-by-day plan

Times are US Central. v6 started 20:38 UTC Dec 1 and is expected to finish about 06:00–07:00 UTC Dec 2.
The only course date in the repo is the Dec 3 progress deck (`docs/presentation_dec3`). **Confirm your
final-presentation slot within Dec 1–8.** The plan assumes it could be as early as Dec 3; if it is
later, move the deck work to the day before your slot.

### 4.1 Now to Dec 9 (course report)

| Day | Person A (analysis/GPU) | Person B (writing) | Gate / output |
|---|---|---|---|
| **Tue Dec 1 (eve)** | Write the §5.1 decision rules into `docs/research/preregistration_v6v7.md` *before* seeing v6. Add `--exclude` to `make_subset.py`; build `bird_meta/fresh400.json`; write `chtc/runs_v7.txt` (A, B, C); mock-test each line. | Report skeleton (§6 outline) with figure/table placeholders. Fix §1.5 inconsistencies. | Pre-registration file exists, with a timestamp before v6 results. |
| **Wed Dec 2** | Morning: pull v6/s6 (check the queue log and per-run `config.json` REVISION); R1 ingestion; R2 pooled estimates; R4 waterfall. Recover scope-3 pilot data (R5) from the snapshot via a short-lived e2 VM, if you have the cloud access. Evening: **launch v7** (~4.5 h). | Write §2 Setting and §3 Characterization (data already final). Hand-check 30 role labels (R6). | Go/no-go on the headline claims using §5.1. Update the Dec 3 deck if presenting. |
| **Thu Dec 3** | Morning: pull v7; fresh-set analysis (same scripts, new subset); s6/s7 scope-3 table. | Present (if Dec 3 slot). Write §5 within-question and §6 memory. | Fresh-set result decides the UGT wording (§5.2). |
| **Fri Dec 4** | Final figures: Pareto with order whiskers, waterfall, evo policy plot, failure-taxonomy bar, scope-3 table. Re-run `make_all.py` end to end. | Write §7 thinking-time configurations and §8 maintenance. | All figures frozen. Numbers come only from `results/analysis`. |
| **Sat Dec 5** | Write §9 sharing and §10 cost; appendix tables (all conditions, protocol changes, review-found bugs). | Write §11 failures/negative results, §12 related work (use [F]-verified citations only). | Full draft. |
| **Sun Dec 6** | Swap drafts: A reads B's sections and checks every number against `results/analysis/*.csv`. | B reads A's sections. | Number-trace pass: each number in the report links to a CSV row or table. |
| **Mon Dec 7** | Threats to validity (R9); abstract; intro rewritten last. | Final presentation slides (if Dec 7–8 slot), reusing report figures. | |
| **Tue Dec 8** | Polish, page budget, appendix, artifact pointers (ARTIFACT_README claims table updated to v6/v7). | Proofread; consistent terminology (session, question, fact, view). | Freeze. |
| **Wed Dec 9** | Submit. Tag the repo state used for the report (do not rewrite history). | | |

**Buffer rule.** If v6 crashed or v7 cannot get an L4 by Dec 3 evening, drop v7 and write the report
from v3–v6. Every P0 item except R5's re-run works without new GPU time.

### 4.2 Dec 10 → workshop submission

Target choice is in §4.3. The schedule below aims at a **~March 2027 SIGMOD-workshop deadline**, with an
optional early shot at an ICLR 2027 workshop (suggested contribution deadline Feb 1, 2027) if one fits.

| Week | Work | GPU |
|---|---|---|
| Dec 10–16 | WS1 code (verified + maintained memory), unit + mock tests; WS6 citation verification; decide the second model (WS2) and smoke-test the Qwen3-8B template and parser on 20 design questions | ~0.5 h smoke ($0.40) |
| Dec 17–23 | **GPU session 1** (about 14 h, about $10): WS1 evo runs ×2 orders; WS2 second-model runs; WS3 fresh-set full (1 order). Analysis as it lands. | ~14 h |
| Dec 24–Jan 3 | Holiday; light analysis only | 0 |
| Jan 4–10 | WS4 board invalidation + WS5 silent-drift code; **GPU session 2** (about 6 h): WS3 second order, WS4, WS5 | ~6 h ($4.30) |
| Jan 11–20 | Workshop draft (6–8 pp): reuse course-report text, cut to the §2.1 story, new Table 1 with 2 models | 0 |
| Jan 21–27 | Internal review: one advisor-style pass and one hostile-reviewer pass; fix the weakest claim | 0 |
| Jan 28–Feb 1 | *Optional:* submit a 4-page version to an ICLR 2027 workshop on agents, memory or efficient reasoning, if one exists and allows later publication | 0 |
| Feb–Mar | Watch SIGMOD 2027 workshop CFPs (workshop proposals were due Dec 8, 2026, with notification Jan 5, 2027, so CFPs appear in January). Optional GPU session 3: second workload. Submit about 2 weeks before the deadline. | ~4 h ($3) |

Total workshop-phase GPU is about 25 h, roughly $18–20. Track VM disk and egress separately.

### 4.3 Venue facts (checked 2026-12-01) and recommendation

| Venue | Status | Fit |
|---|---|---|
| **CIDR 2027** (Amsterdam, Jan 24–27, 2027) | **Closed.** Papers were due Aug 4, 2026, 6 pages, notification Oct 6 ([CIDR 2027 CfP](https://www.cidrdb.org/cidr2027/cfp.html)). | CIDR 2028 (about Aug 2027, 6 pp) is a good later target for the "agent-first data systems" follow-up to Liu et al. (CIDR 2026). |
| **MLSys 2027** | **Closed.** Paper deadline Oct 30, 2026 ([MLSys](https://mlsys.org); [mldeadlines](https://mldeadlines.com/conference/mlsys-2027/)). | — |
| **SIGMOD 2027** (Huntington Beach, Jun 13–18, 2027) | Research rounds are closed (last was Oct 17, 2026). Regular workshop proposals are due Dec 8, 2026 (notification Jan 5, 2027), so **workshop paper CFPs come in Jan–Feb 2027** ([SIGMOD 2027 dates](https://2027.sigmodconf.hosting.acm.org/calls_papers_important_dates.shtml)). For reference, 2026 workshops were due early–late March: DEEM 2026 on Mar 6, 8 pp ([DEEM](https://deemworkshop.github.io/)); SynthAI 2026 on Mar 20, 8 pp ([SynthAI](https://synthetic-data-sigmod.github.io/syndata2026/cfp.html)). aiDM ran in 2026 as its 9th edition. | **Primary target.** aiDM- or DEEM-style workshops fit "AI for data management" and "data for ML systems". |
| **VLDB 2027** (Athens, Aug 23–27, 2027) | Research track deadlines are on the 1st of each month until March 2027 ([VLDB 2027 dates](https://vldb.org/2027/important-dates.html)). Workshop dates are not yet posted. 2026 analogues: DASHSys (data-centric agents) was due Jun 2, 2026, with 8 pp long / 4 pp short papers ([DASHSys](https://dashsys-workshop-vldb.github.io/)); NOVAS was due Jun 21, 2026, with 6 pp regular / 4 pp short papers ([NOVAS](https://novasworkshop.org/)). | **Secondary target**, with the fuller version (2 models, WS4). DASHSys is the closest topical match if it recurs. Not a full PVLDB paper by March: that needs G1 + G3 + a second benchmark. |
| **ICLR 2027 workshops** | Suggested contribution deadline Feb 1, 2027; mandatory notification Feb 26, 2027 ([ICLR 2027 call for workshops](https://iclr.cc/Conferences/2027/CallForWorkshops)). The accepted workshop list (notification Nov 29, 2026) still needs checking. | Optional early, non-archival venue, if a workshop on agents, memory or efficient reasoning exists. Check its dual-submission policy before planning to also submit to SIGMOD. |

**Recommendation:** a SIGMOD 2027 workshop (archival, DB audience, deadline likely in March). Before that,
optionally a non-archival ICLR 2027 workshop for feedback. Plan the full version for a VLDB 2027
workshop or CIDR 2028.

---

## 5. Risks and fallback positions

### 5.1 Decision rules to fix before opening v6 (write them into the repo first)

Primary family (Holm within it):
- H-cost (nothink_mem vs baseline, output tokens);
- H-acc (ugt vs baseline, pooled orders);
- H-equiv (nothink_mem vs combo, TOST ±5);
- H-maint (refresh vs stale, LLM s);
- H-poison (verified vs unverified memory, poisoned-join answers).

Everything else is exploratory.

| Outcome | Rule | What we then claim |
|---|---|---|
| UGT pooled over 3 orders | **Strong:** pooled Δ vs the 3-order baseline mean (43.6%) ≥ +8 pts, cluster CI > 0, every order ≥ 45.3%, **and** the fresh set gives Δ ≥ +6 with CI > 0 | "Uncertainty-gated thinking with verified memory is both cheaper (−70% LLM s) and more accurate (+X [CI]) than the baseline, confirmed on unseen questions." |
| | **Medium:** pooled Δ between +4 and +8, or the fresh set is positive but its CI touches 0 | "UGT is the most accurate point on the frontier. Its gain over the baseline is +X [CI] and is not distinguishable from the other memory configurations." |
| | **Weak:** pooled Δ < +4, or the fresh set ≤ 0 | Drop the accuracy claim. UGT becomes an operating point: "+117 tokens buys +Y points over no-thoughts" (elasticity). Name the v5 result as order-specific in the limitations. |
| nothink_mem pooled | Equivalent to combo at ±5 (TOST) | "No-thought agent with verified memory matches the combo at 21% of the baseline's output tokens." |
| | Lower than combo by > 5 | Lead with `v5_mem_ngram` (10.1 s, 51.0%) as the frontier point instead. Report nothink as the extreme cost point with its accuracy cost. |
| v6 ablation | Memory's marginal saving given short+loop+ngram has a CI that excludes 0 | Memory contributes X% of the stack in tokens. |
| | Memory's marginal saving ≈ 0 | Memory's value is steps, accuracy in the no-evidence regime (+7.3) and robustness. Thought removal carries the time. Re-frame C3 as "verified facts make thought removal safe". This needs nothink with memory vs nothink without memory; v4_no_thoughts_ngram (45.0%, 13.8 s) gives a cross-version comparison. |
| Granularity (v6_evo_refresh_table vs v4 evo_refresh) | CI of Δ s/q includes 0 | "On this workload granularity is second-order: each change touches about 2.5 facts." Cross-version caveat; WS1 re-runs it on the same code. |
| s6 injection | Admission rate of false facts: off ≈ 100%, on lets joins through, strict ≈ 0 | That is the claim: an admission-rate table, which is deterministic. Accuracy deltas on 109 questions are exploratory. |
| Semantic cache / workflow baselines | Semantic cache ~0 hits; workflow ≈ combo | "Answer-level and workflow-level reuse find nothing to hit on non-repeating workloads. Fact-level reuse does." Keep the Zipf run for the workshop. |

### 5.2 Risk register

| Risk | Likelihood | Impact | Mitigation / fallback |
|---|---|---|---|
| UGT does not reproduce (orders or fresh set) | Medium. Echo moved 11 pts across orders, and the baseline moved 3. | High for an accuracy headline; low for the recommended story | The §2.1 story never needed it. Fallback headline: "−79% decoded tokens, no detectable accuracy loss, plus a measured, fixable failure taxonomy of reuse." |
| v6 VM crashed or partial | Low–Medium (driver incident already happened) | Medium | The `shutdown +900` backstop exists. Check `runs_v6/*` completeness. Priority order in runs_v6.txt puts repeats first, so even a partial run gives R2. |
| No L4 for v7 by Dec 3 | Medium (stockouts 11/25–29) | Low for the course | Skip v7. The fresh-set confirmation moves to workshop session 1. State "confirmation pending" in the report. |
| Scope-3 pilot data unrecoverable | Medium | Medium (professor focus) | v7-B re-creates same-code references in about 45 minutes. If v7 does not happen, report scope 3 from s6 plus the simulation only, and remove "−13%". |
| Grader or reviewer: "held-out reused across rounds" | High if not addressed | High | Fresh set (R10/WS3). Explicit disclosure; it is already partly in results.md and should be made prominent. |
| Reviewer: "engine features, not your contribution" | High | Medium | Lead with output tokens and steps. Report every time saving against an engine-matched baseline (ngram baseline). |
| Reviewer: "7B, 2024 model; thoughts may matter for reasoning models" | High (workshop) | Medium | WS2 (Qwen3-8B thinking). For the course report, state it as a limitation. |
| Reviewer: "synthetic changes, announced; BIRD has no real drift" | Medium | Medium | WS5 silent drift. Describe the change stream's realism honestly (renames, recodes and deletes are common schema/data evolution operations). |
| Citation errors (2026 arXiv neighbours with similar names, e.g. two MERITs) | Medium | High (credibility) | WS6. Cite only [F]-verified items in the course report. |
| Scope creep: new mechanisms (interpretive memory, reflection baselines, single-flight) eat the report week | High (pattern visible in the git log) | High | **Freeze mechanism development until Dec 9.** Unrun code goes in "future work", not in results. |

### 5.3 Minimum defensible report (the worst case)

If v6, v7 and the scope-3 recovery all fail, the report can still claim:
- S1–S7;
- M1–M6 with their caveats;
- the failure taxonomy;
- the cost model;
- the negative results.

That is a complete, honest course report on "where reasoning cost goes and how verified, maintained
reuse removes most of it". Every accuracy statement is phrased as "no detectable change [CI]", and the
UGT result is presented as a single-order observation that motivates future work.

---

## 6. Recommended outline for the final report

Target length: about 10–12 pages plus appendix (confirm with the course instructions). Use the ACM or VLDB
template. Title as in §2.1.

| § | Section | Content | Existing tables and figures to use | New |
|---|---|---|---|---|
| — | Abstract | Problem, the view framing, 3 headline numbers (tokens −79%, refresh −8.5 s/q at about 10 ms per change, poisoned joins → 0), the accuracy statement per §5.1 | — | write last |
| 1 | Introduction | Data agents spend their time thinking. Reasoning reuse across sessions = sharing across agents over time. Why reuse needs view semantics. Contributions (§2.2). | — | Fig 1: fact lifecycle diagram |
| 2 | Setting and methodology | Harness, BIRD→DuckDB (parity 1,426/1,534), subset 98/300, Qwen2.5-Coder-7B, vLLM 0.31, greedy. Metrics (output tokens first, then LLM s, $). Statistics (paired + cluster bootstrap, McNemar, TOST, primary family). Disclosure of adaptive held-out reuse and the fresh set. | results.md "Setup"; ARTIFACT_README §3 | Table 1: setup; protocol-change summary (details to the appendix) |
| 3 | Where the cost goes (C1) | Latency model; roles; repetition within, across questions and across agents | REPORT §1 latency table; `characterization/roles.png`; REPORT §4 repetition table (baseline rows); scope3_runbook §1 (DB 0.13%) | Hand-check agreement (R6) |
| 4 | Reuse as materialized views | Taxonomy by scope × what is reused; the view-analogy table, including where it breaks | reuse_taxonomy.md §2 (condensed) and §3 | — |
| 5 | Within-question mechanisms | Prefix cache, short/no thoughts, loop stop, mask_obs (breaks the cache), error hints (hurt) | results.md v3 table (selected rows); `elasticity.md` | — |
| 6 | Cross-question verified memory | db_memory vs prefix placement; the no-evidence result; break-even; poisoned joins and the key-join check; memory vs full-schema prefix; v6 memory-size sweep | v3 memory rows; `cost/breakeven.png`; failure_taxonomy §3.1 counts; v5 schema rows | v6 memsize table |
| 7 | Thinking-time configurations | The stack and its ablation; headline configurations pooled over orders; Pareto; batch-1 latency; $/1k | `pareto/pareto_llm_s.png` (redraw with tokens on x and order whiskers); REPORT §1 cost table (v5 rows); REPORT §5 stats rows | Fig: waterfall (R4); Table: pooled headline (R2); Table: w1 latency (v6 group 6); fresh-set table (v7-A) |
| 8 | Memory under database change | Change stream; policies; exposure; maintenance cost; granularity | REPORT §6 both tables; `compare_evolving.md`; failure_taxonomy §3.2 (no-answer doubling) | Fig: policy bars (s/q + invalid facts shown); v6 table-level row |
| 9 | Sharing across concurrent agents | Simulation upper bound (15%); pilot; injection × verification | REPORT §4 cross-agent columns | Table: scope 3 (R5 + s6 + s7) |
| 10 | Cost accounting beyond the GPU | Token-priced view; two-sided warehouse model; crossover | REPORT §1 API column; `warehouse/scale_sweep.png`; warehouse crossover table (subset) | — |
| 11 | Failure analysis and negative results | Taxonomy by primary cause; reuse-specific classes and their remedies; negative-results table | failure_taxonomy.md §2 (condensed to about 8 runs) and §4; results.md v4 review bullets; Dec 3 deck negative-results slide content | Fig: stacked bar of primary causes (baseline / combo / v5_mem / ugt / echo / evo_stale / evo_refresh) |
| 12 | Related work | Agent memory; staleness and invalidation; agent-first data systems; efficient reasoning; serving and KV reuse; semantic caching; classical views (Gupta & Mumick, DBToaster, Dar et al.) | literature_gaps §1–2 ([F] items only) | — |
| 13 | Limitations and threats to validity | R9 list | ARTIFACT_README §9; REPORT caveats | — |
| 14 | Conclusion and future work | G1 (provenance at predicate level, silent drift), G2 (per-step cost-based optimizer), G3 (board consistency), second model and benchmark | literature_gaps §3, §5 | — |
| A | Appendix | All conditions × all versions; protocol changes; harness bugs found by the two reviews (a validity lesson); learned stop; warehouse sensitivity; full stats family | results.md tables; `stats/comparisons.csv`; `learned_stop/REPORT.md`; warehouse §4 | — |

**Figure budget for the body:**
1. Lifecycle diagram (new).
2. Roles (`characterization/roles.png`).
3. Waterfall (new, from v6).
4. Pareto (redrawn).
5. Evo policies (new, from existing CSVs).
6. Failure causes (new, from `primary.csv`).

Optional: break-even (`cost/breakeven.png`) and the warehouse scale sweep.

**Writing rules for this report:**
- Every number cites its run and table.
- Accuracy is always "Δ [CI], n orders".
- Time is always paired with output tokens.
- "Post-hoc" is stated where it applies (combo, v4_best, elasticity and break-even pairs).

---

## 7. Smaller critical notes on code and artifact

- **`MaintainedMemory` extends `DBMemory` (v3/v4 memory), not `DBMemoryV5`.** This is the single most
  important code gap for the thesis (WS1).
- **UGT's probe doubles prompt tokens** (8,324 vs 4,821 per question for v5_mem_ngram). The probe shares
  the prefix, so GPU cost is small. Under API billing, every cached-prompt read is billed, and the API
  view ($2.20 vs $1.65 per 1k) shows it. Mention this when discussing API deployment.
- **`v5_nothink_mem_ngram` has more steps than UGT** (4.4 vs 3.3) and computed prompt tokens +263 vs
  combo. Without thoughts, the agent explores more. The cheap configuration is cheap because of
  decoding, not because it reasons less often.
- **`semantic_cache` on BIRD** is a near-certain no-op (no repeated questions). Pair it with the Zipf
  workload, or frame it explicitly as "nothing to hit".
- **`singleflight`** saves DB time only, by its own docstring. Keep it out of the thinking-time story.
  At most it belongs in the warehouse section.
- **Build artifacts.** Binary tarballs in `chtc/` and an empty untracked `build_deck.py` at the repo root
  should not ship in the artifact. Keep the tarballs out of git, or document them.
- **Code is ahead of evidence.** Interpretive memory (593 lines), reflection baselines, single-flight,
  the Zipf workload and learned_stop are all unrun on GPU. In the report, list them under future work
  or the artifact, not under results.

---

*Venue sources checked 2026-12-01: [CIDR 2027 CfP](https://www.cidrdb.org/cidr2027/cfp.html),
[SIGMOD 2027 important dates](https://2027.sigmodconf.hosting.acm.org/calls_papers_important_dates.shtml),
[VLDB 2027 important dates](https://vldb.org/2027/important-dates.html),
[ICLR 2027 call for workshops](https://iclr.cc/Conferences/2027/CallForWorkshops),
[MLSys](https://mlsys.org), [MLSys 2027 on mldeadlines](https://mldeadlines.com/conference/mlsys-2027/),
[DEEM 2026](https://deemworkshop.github.io/), [SynthAI@SIGMOD 2026](https://synthetic-data-sigmod.github.io/syndata2026/cfp.html),
[DASHSys @ VLDB 2026](https://dashsys-workshop-vldb.github.io/), [NOVAS 2026](https://novasworkshop.org/).
The CS 839 course page was not found online. The Dec 9 report date is from the request, and the Dec 3
date is from the deck in the repo.*
