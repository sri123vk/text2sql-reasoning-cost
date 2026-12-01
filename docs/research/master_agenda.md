# Master Research Agenda: Reasoning Reuse as a Database Problem

*PI agenda, 2026-12-01. Branch `maintained-memory`. Planning document only: no code, results or other docs were changed, nothing was committed, and no GPU or cloud was used. There is no deadline. Time is not the constraint; money and GPU are moderate.*

**Inputs read.** `docs/literature_gaps.md`, `docs/research/theory.md`, `docs/research/generality.md`, `docs/research/audit_and_roadmap.md`, `docs/research_plan.md`, `docs/failure_taxonomy.md`, `docs/reuse_taxonomy.md`, `results.md`, `results/analysis/REPORT.md`, `results/analysis/warehouse/REPORT.md`, `results/analysis/learned_stop/REPORT.md` and `HANDOFF.md`. `docs/research/serving.md` did not exist when this was written. The systems projects (SY1–SY3) should be reconciled with it when it lands.

**Citation tags.**
- **[F]**: abstract page fetched and read in this session.
- **[S]**: found by web search in this session; title, ID and claims come from search-result text only. Open the paper before citing it.
- **[R]**: already verified in the repo docs (`literature_gaps.md`, `theory.md`, `generality.md`), with the tag those docs give it.

URLs are in §8.

**Cost basis** (prices from `generality.md`, checked 2026-12-01; re-check before spending):

| Hardware | Spot | On-demand |
|---|---|---|
| L4 | $0.42/h | $0.71/h |
| RTX PRO 6000 96 GB (GCP G4) | $1.74/h | — |
| A100-80GB | $3.04/h (us-central1), $1.84/h (us-east5) | — |

- One 398-question BIRD run with the 7B model takes 0.2–0.9 L4-h, about $0.10–0.40 at spot.
- All dollar figures below are spot prices with no contingency. On-demand is about 1.7×. Section 6 adds a contingency.

---

## 0. Summary

1. **The project already has a durable core.** In a ReAct text-to-SQL agent, cost is decoding:
   - one output token costs about 63 ms, and LLM time fits output tokens with R² 0.98;
   - 64% of output tokens are Thought text;
   - 91% of exploration-fact derivations repeat a fact that an earlier session on the same database already derived;
   - a training-free stack cuts output tokens per question from 584 to 122 with no detectable accuracy loss;
   - maintained memory keeps 0 invalid facts in view at about 10 ms per change.

   The fragile parts are the single-order +13.0-point UGT result on a reused held-out set, and the scope-3 (sharing) evidence (`audit_and_roadmap.md` §1).

2. **The long-term line I recommend is a dissertation-scale programme built on the three classical DBMS pillars:**
   - **T1, Materialization:** reasoning artifacts as maintained, certified views.
   - **T2, Optimization:** cost-based choice among reuse, verify, think, explore and stop, with trained "physical operators".
   - **T3, Concurrency control:** consistency and robustness of reasoning memory shared by concurrent agents.

   T1 and T2 are strong. T3 is a riskier third pillar with explicit kill criteria (§2.4).

3. **24 ranked projects follow (§3).** They group into seven areas:
   - evaluation (5);
   - thinking-time reduction (6), from training-free to SFT/RL/latent;
   - optimization (1);
   - reuse and memory (5);
   - multi-agent (3);
   - systems (3);
   - theory (1).

   Three enabling infrastructure items are listed separately (X1–X3).

4. **The critical path is short.** Confirm the headline claims on fresh questions (EV1). Unify verified and maintained memory (RM1). Build a BIRD-train trajectory corpus (X1). Pilot a native thinking model (X2 → TT2). Run the free offline theory checks. Almost everything else hangs off these (§4, §5).

5. **Total programme cost:**
   - about $0.85k–1.95k at spot before a 30% contingency ($1.1k–2.5k with it), of which $30–150 is API spend;
   - roughly 60% of that is two training projects: RL with a cost penalty, and latent/structured thoughts. Both are deliberately placed late, behind cheaper gates.

---

## 1. Starting position (what the agenda builds on)

| Evidence | Strength | Source |
|---|---|---|
| Decoding dominates: 63 ms per output token vs 0.2–0.4 ms per uncached prompt token; DB time is 0.13% | Solid | REPORT §1; audit S1 |
| Redundancy:<br>• 64% of output tokens are Thought text;<br>• 19% of steps exactly repeat an earlier step;<br>• 91% of fact derivations re-derive an earlier question's fact (27% of output tokens) | Solid (heuristic labels; hand check pending) | REPORT §4 |
| Stack: output tokens 584 → 122 (−79%), LLM s 37.9 → 6.3, no detectable EX change | Solid on cost; accuracy "no detectable change" (TOST ±3 fails) | audit S4, S5 |
| UGT + verified memory: 55.3% (+13.0, Holm p = 0.0016) | **Weak:**<br>• single order;<br>• adaptively reused held-out set;<br>• about a third of the gain is from card_games;<br>• the gating increment alone is +4.3, n.s. | audit W-a; theory §7 #3 |
| Verification removes poisoned joins (13–19 → 0 per run) | Solid (partly by construction) | failure_taxonomy §3.1 |
| Maintenance:<br>• refresh −8.5 s/q;<br>• stale memory forfeits the saving and doubles non-convergence;<br>• 80% of affected facts are false invalidations under column keys | Moderate:<br>• one run per policy;<br>• unverified memory;<br>• announced changes only | REPORT §6; theory R1 |
| Sharing adds about 15% of derivations beyond private memory (simulation); −13% LLM time (pilot) | Weak (pilot data not in repo) | REPORT §4; audit W-b |
| Learned stopping: +4.8 points of savings on top of LoopStop; hindsight bound 28.5%; p_up AUC 0.77 | Offline only | learned_stop/REPORT |
| Code ahead of evidence: interpretive memory, single-flight, Zipf workload, reflection baselines | Unrun | audit W-f |

**Pending:** v6 (repeats, ablations, memory-size sweep, baselines, table granularity, w1 latency) and s6 (false-fact injection) were running when this was written. The decision rules in `audit_and_roadmap.md` §5.1 apply to them. Each project below states how a v6 outcome changes its priority, where that matters.

---

## 2. Long-term research theses

### 2.0 One dissertation, three pillars

**Proposed dissertation title:** *Reasoning Reuse as a Database Problem: Materialization, Optimization and Concurrency Control for the Reasoning of LLM Data Agents*

Each pillar mirrors a classical DBMS component:

| DBMS component | Pillar |
|---|---|
| Storage and views | T1: what is stored, and when it is valid |
| Query optimizer | T2: how a request is executed at least cost |
| Transaction manager | T3: what concurrent readers and writers may see |

The unifying object is the **reasoning artifact** (a fact, an interpretation, a plan, an answer). Each artifact has:
- a defining probe, when one exists;
- lineage over database keys;
- a validity state;
- a cost to re-derive.

The project's existing measurements already fix the cost model that ties the pillars together: output tokens dominate, and verification probes are almost free in DB time at BIRD scale but not at warehouse scale (warehouse/REPORT.md).

### 2.1 Thesis T1: Materialized reasoning

**Claim.** Reasoning an agent derives about a database should be stored as *materialized views over the database*. That means:
- dependencies derived mechanically from the executed probe SQL, not declared by an LLM;
- exact certification where a probe exists;
- anytime-valid statistical certification where it does not;
- incremental maintenance under announced change, and audited maintenance under silent change.

Done this way, reuse is both cheap and safe. The classical view-maintenance toolkit applies directly:
- irrelevant-update filtering;
- counting deltas;
- query–update independence;
- provenance semirings.

**Why it is open.** Late-2026 memory-invalidation work states dependencies with an LLM writer, which fails when a dependency is missed:
- Tether [R]: 9.4–22.1% unsafe when dependencies arrive in other sessions;
- PACMI [R].

Other neighbours leave related gaps:
- **Invalidation Contracts** [R/S] shows that coarse, table-level invalidation destroys reuse.
- **Reasoning Contraction** [R] certifies only with exact verifiers and tracks answers, not dependencies.
- **MemForest** [S] borrows materialized-view ideas for agent memory. It notes that LLM-generated views have no incremental maintenance rule, and it rebuilds views from their children instead.

None of them works on a database change stream, where lineage can be computed from SQL.

**Paper sequence.**

| # | Formal title (working) | Core projects | Target venue (check CFPs) |
|---|---|---|---|
| P1.1 | *Reducing Reasoning Cost in Text-to-SQL Agents by Reusing Verified and Incrementally Maintained Database Facts* | EV1, RM1 + existing v3–v6 | SIGMOD 2027 workshop (deadline about March 2027) |
| P1.2 | *Provenance-Derived Maintenance of Agent Reasoning Memory under Announced and Silent Database Changes* | RM2, RM1, EV2, EV3, TH1 (R1, R2) | PVLDB / SIGMOD research track |
| P1.3 | *Anytime-Valid Certification of Interpretive Knowledge in Database Agents* | RM3, EV3 (LiveSQLBench knowledge base), TH1 (R6) | VLDB or an ML venue (NeurIPS / ICLR) |
| P1.4 | *A Benchmark for Reasoning Reuse under Question Repetition, Data Change and Concurrent Agents* | EV4, RM4 | NeurIPS Datasets & Benchmarks, or VLDB EA&B |

**Kill criterion.** T1 reduces to engineering if both of these hold:
- EV1 or v6 shows memory adds no token saving beyond thought removal (the audit §5.1 rule "memory's marginal saving ≈ 0");
- RM2 finds no regime where provenance-derived maintenance beats "flush on change and re-derive". The candidate regimes are warehouse scale, silent drift and interpretive facts.

In that case, fold T1 into T2 as "verified facts make thought removal safe".

### 2.2 Thesis T2: Cost-based optimization of agent reasoning

**Claim.** Each step of a data agent is a choice among physical plans:
- act from certified memory without a thought;
- verify, then act;
- think briefly;
- think at length (native reasoning);
- explore the database;
- stop and submit the fallback.

The choice can be made like query optimization:
- learned estimators of token "cardinality" (cost);
- calibrated estimators of correctness ("selectivity");
- a Lagrangian objective, with finite-sample risk control (conformal risk control / Learn-then-Test) and optimal-stopping structure (Snell envelope).

**Trained operators.** Training methods do not compete with the optimizer; they are physical operators that make cheap plans more accurate. The candidates are:
- self-distilled terse policies;
- cost-penalized RL;
- latent thoughts;
- hidden-state probes;
- agent-trained speculative heads.

**Why it is open.** Neighbours choose effort, mode or memory strategy, but never *reuse vs verify vs think* per step with cost and risk estimates:
- per-step effort routers: ARES and CogRouter [R], both trained;
- calibrated per-step escalation: STEPGATE [R];
- per-task memory strategy: LIMBO [R];
- turn-budget RL for text-to-SQL: SQL-Trail [F];
- RL over reasoning mode and token budget: Ada-SQL [R];
- a cost-based optimizer for semantic operators, not agent steps: Abacus [S].

The probe optimizer of CIDR'26 [R] and Kaoudi & Giurgiu [R] are unevaluated visions. My searches found no cost-based optimizer over an agent's own reasoning steps with token-cardinality estimates.

**Paper sequence.**

| # | Formal title (working) | Core projects | Target venue |
|---|---|---|---|
| P2.1 | *Risk-Controlled Uncertainty-Gated Thinking for Tool-Using Database Agents, with and without Native Reasoning* | TT1, TT2, EV2 | efficient-reasoning / agents workshop, then an ML main track |
| P2.2 | *Cost-Based Optimization of Agent Reasoning Steps with Learned Token-Cost and Correctness Estimators* | OP1, TT3, TH1 (R3, R5), EV2, EV5 | CIDR 2028 or PVLDB |
| P2.3 | *Training Database Agents to Reason Only When Reuse Fails: Self-Distillation and Cost-Penalized Reinforcement Learning with Persistent Memory* | TT5, TT6, (TT7) | ICLR / NeurIPS main track |
| P2.4 | *Serving Database Agents Efficiently: Agent-Trace Speculative Decoding and Schema-Constrained Generation* | SY1, SY2, (SY3) | MLSys / EuroMLSys |

**Kill criterion.** If TT2 and OP1a show that one fixed plan is on the frontier for almost every question (for example, no-thoughts everywhere, with a per-question oracle gain under 2 points), the optimizer has nothing to choose. Then T2 becomes "never think out loud; train the terse policy" (TT5/TT6 only).

### 2.3 Thesis T3: Concurrency control for shared reasoning memory

**Claim.** When concurrent agents share derived knowledge, the problem is a *transaction* problem, not a retrieval problem:
- reads during exploration may be stale;
- a commit (submit) must validate its lineage;
- writes (fact publication) must be admitted against adversarial or mistaken writers.

The classical tools carry over:
- bounded staleness (PBS);
- leases and TTLs (the square-root law, theory R4);
- optimistic validation at commit (Kung & Robinson, theory Thm 4c);
- quorum admission.

They give predictive, testable models. The project's data already say that the speed gain of sharing is second-order (+15% simulated). **T3's value is safety and robustness, not speed.** The thesis should say so.

**Why it is open.**
- Yu et al. [R] call multi-agent memory consistency the most pressing open challenge.
- Token Coherence [R] is simulation only.
- Khan [S] catalogues concurrency anomalies with formal verification and a pilot.
- CoAgent [R] handles write conflicts on tools.
- Governance papers [S] discuss false-memory persistence without evaluation.

My searches found no evaluated study of stale reads *and* poisoning together in a shared knowledge store over a changing database.

**Paper sequence.**

| # | Formal title (working) | Core projects | Target venue |
|---|---|---|---|
| P3.1 | *Consistency Models for Reasoning Memory Shared by Concurrent Database Agents* | MA1, MA3, TH1 (R4) | VLDB workshop (DASHSys-style) or CIDR 2028 |
| P3.2 | *Robustness of Verified Shared Agent Memory to Poisoned and Adversarial Facts* | MA2, RM3 | SIGMOD/VLDB, or a security-for-ML venue |

**Kill criterion.** Suppose that, with agents concentrated on 2–3 databases, the shared board adds under 5% token saving over private memory and k = 0 (synchronous) consistency costs under 1% of time. Then the speed and consistency story is closed: T3 becomes one section of P1.2. P3.2 (poisoning) survives on its own, because its value does not depend on contention.

### 2.4 How the theses rank

- **T1** is the most novel and most database-native. Its riskiest part (RM2's gain over flush) is cheap to test offline.
- **T2** has the most reviewer pull in 2027, because native-reasoning models make thinking-time reduction matter more. It also has the most competition (Ada-SQL, SQL-Trail, ARES, ALAR).
- **T3** is the professor's second focus but has the weakest evidence. Run its cheap gates (MA1 offline simulation, MA2 admission table) before investing.

---

## 3. Ranked projects

Ranking criterion: value to the theses × probability of a clean result ÷ cost, with prerequisites ranked ahead of what they unlock.

"PW" is person-weeks of development and analysis, a rough estimate.

### 3.1 Ranking table

| Rank | ID | Project | Area | GPU / API $ (spot) | PW | Risk | Feeds |
|---|---|---|---|---|---|---|---|
| 1 | EV1 | Pre-registered confirmation on fresh questions + corrected BIRD gold | Evaluation | $10–20 | 2 | Med (for UGT) | all; P1.1 |
| 2 | RM1 | Verified and maintained memory as one system | Reuse | $4–10 | 2 | Low | P1.1, P1.2 |
| 3 | RM2 | Predicate-level IVM with lineage from probe SQL + silent-drift audits | Reuse | $3–8 | 4–6 | Med | P1.2 |
| 4 | TT2 | Memory-conditioned native thinking (Qwen3 thinking on/off/gated) | Thinking time | $8–15 | 3 | Med–High | P2.1 |
| 5 | EV2 | Model generality: Qwen3-8B, Qwen2.5-Coder-32B, Qwen3-32B | Evaluation | $30–45 | 2–3 | Med | P1.2, P2.x |
| 6 | OP1 | Cost-based per-step reasoning optimizer | Optimization | $3–8 | 5–6 | Med | P2.2 |
| 7 | TT5 | Self-distillation of terse, memory-conditioned agent trajectories | Thinking time (trained) | $40–80 | 4 | Med | P2.3 |
| 8 | EV3 | LiveSQLBench-Lite (SQLite) + Spider 2.0-Lite local (+ Mini-Interact later) | Evaluation | $10–20 | 3 | Med (accuracy floor) | P1.2, P1.3 |
| 9 | RM3 | Interpretive facts with anytime-valid certification | Reuse | $3–8 | 4 | Med–High | P1.3 |
| 10 | TT1 | Risk-controlled UGT thresholds (CRC / LTT) + held-out shadow probes | Thinking time | $1–2 | 1 | Low | P2.1, TH1 |
| 11 | TT3 | Hidden-state probes and optimal stopping (Longstaff–Schwartz) | Thinking time | $8–15 | 3–4 | Med | P2.2 |
| 12 | MA1 | Consistency models for the shared board | Multi-agent | $2–5 | 3 | Med (low contention) | P3.1 |
| 13 | MA2 | Poisoned-fact robustness with adaptive adversaries | Multi-agent | $3–6 | 3 | Low–Med | P3.2 |
| 14 | TH1 | Consolidated guarantees for materialized reasoning | Theory | $0 | 4–6 (spread out) | Med | P1.2, P1.3, P2.2, P3.1 |
| 15 | RM4 | Zipf workloads, certified answer-level reuse, certification-load law | Reuse | $3–8 | 3 | Med | P1.4, P1.2 |
| 16 | SY1 | Speculative decoding with draft heads trained on agent traces | Systems | $60–100 | 3–4 | Med | P2.4 |
| 17 | TT6 | Multi-question RL with a token/step cost penalty | Thinking time (trained) | $400–900 | 8–10 | High | P2.3 |
| 18 | EV4 | ReuseBench: benchmark for reuse under repetition, change, concurrency | Evaluation | $100–200 | 8–12 | Med | P1.4 |
| 19 | RM5 | Cross-database transfer of verified facts | Reuse | $5–10 | 4 | High | P1.2 (section) or standalone |
| 20 | EV5 | API models: cost-model validation and the native effort knob | Evaluation | $30–150 API | 2 | Low–Med | P2.2, P1.2 |
| 21 | SY2 | Grammar- and schema-constrained decoding from maintained memory | Systems | $3–5 | 3 | Med | P2.4 |
| 22 | MA3 | Cooperative cold-start exploration and single-flight | Multi-agent | $2–4 | 2 | Med (small effect) | P3.1 |
| 23 | TT7 | Trained structured or latent thoughts | Thinking time (trained) | $100–300 | 6–8 | High | P2.3 |
| 24 | SY3 | Scheduling and KV management for maintained agent context | Systems | $5–10 | 3 | Med (bounded gain) | P2.4 |

**Enablers (not ranked, but on the critical path).**

| ID | Item | $ | PW | Unlocks |
|---|---|---|---|---|
| X1 | **BIRD-train data engine.** Trajectory corpus over the 69 BIRD-train databases (9,428 questions [S]) with memory on: <br>• recorded LLM calls (`--record-llm`);<br>• per-step features;<br>• hidden states at action tokens (via an HF replay sidecar). | $10–25 | 2 | TT3, TT5, TT6, TT7, OP1, SY1, RM5 |
| X2 | **Reasoning-model harness:**<br>• `--reasoning-parser qwen3`;<br>• reasoning vs content token split in `rr/llm.py`;<br>• stop-string and prefill tests;<br>• `max_tokens` / thinking caps. | $1–2 | 1 | TT2, EV2 |
| X3 | **Pre-registration and statistics pipeline:**<br>• a dated hypothesis file per GPU session;<br>• a primary-family Holm correction;<br>• cluster bootstrap;<br>• TOST, ±3 and ±5;<br>• order-pooled estimates as the default in `make_all.py`. | $0 | 1 | every claim |

### 3.2 Project cards

Each card gives: hypothesis, method, experiments, metrics, expected result, risk, cost, dependencies, novelty against cited work, and the paper it feeds.

---

#### EV1. Pre-registered confirmation on fresh questions, and robustness to corrected BIRD gold

- **Hypotheses.** Three, pre-registered before any run:
  - **H-cost:** `nothink_mem_ngram` cuts output tokens ≥ 70% vs baseline on unseen questions.
  - **H-acc:** UGT + verified memory beats baseline by ≥ 6 points, with cluster CI > 0, pooled over 3 orders.
  - **H-equiv:** `nothink_mem` is within ±5 points of combo (TOST).
  - Each headline delta also keeps its sign under corrected gold.
- **Method.**
  - Add `make_subset.py --exclude bird_meta/subset.json` and build the fresh set from the about 1,028 parity-passing dev questions never used (audit R10/WS3).
  - Keep BIRD order within each database.
  - Commit the run list and hypotheses before launch (X3).
  - Re-score all existing runs on the 211 held-out questions whose text is unchanged in `birdsql/bird_sql_dev_20251106`; 32 of these have changed gold (generality §4).
  - Check whether the 100-example corrected subset of Jin et al. [S] overlaps our questions, and re-score on the overlap.
- **Experiments.** Six configurations × 3 question orders on the full fresh set, with UGT taus from the existing design calibration:
  - baseline, baseline_ngram, combo_ngram, mem_ngram, nothink_mem_ngram, ugt_ngram.
- **Metrics.**
  - Output tokens/q (primary cost), LLM s/q, EX;
  - paired and database-cluster CIs, McNemar, TOST;
  - per-database concentration of gains (card_games share).
- **Expected result.** H-cost and H-equiv hold. H-acc lands in the audit's "medium" band (+4 to +8 points): the UGT gain shrinks but stays positive. A gain of ≥ +6 with cluster CI > 0 would make the accuracy result strong.
- **Risk.**
  - UGT may not replicate (medium-high). The echo variant moved 11 points across orders.
  - Corrected gold may move rankings. Jin et al. [S] report a weak rank correlation between the original and corrected subsets.
  - Both are informative outcomes, not failures.
- **Cost.** 18 runs × about 2.6× a 398-question run ≈ 20–30 L4-h ≈ **$10–13 spot** ($15–21 on-demand). Re-scoring is $0.
- **Dependencies.** X3. It should follow the v6 ingestion, so that v6 repeats and the fresh set pool cleanly.
- **Novelty.** Not a novelty item. It is what makes every other claim citable. The gold-robustness check answers the critique of Jin et al. [S] and the BIRD-clear revision cited by MCI-SQL [S] directly.
- **Feeds.** P1.1 and every later paper. It sets the frozen "reference configurations" for the agenda.

#### RM1. Verified and maintained memory as one system

- **Hypothesis.** Porting dependency-keyed maintenance onto `DBMemoryV5` gives three things at once:
  - the evo refresh saving (−8.5 s/q earlier);
  - zero poisoned-join answers (24 in v4 `evo_refresh`);
  - zero content-invalid facts shown.
- **Method.**
  - `MaintainedMemory` currently subclasses `DBMemory`. Rebase it on `DBMemoryV5`, with dependency keys for key-join facts, example-value facts and column-location facts (catalog fallback).
  - Make every defining query deterministic, with `ORDER BY` / sorted digests. This fixes theory §7 #7: `SELECT DISTINCT … LIMIT k` under `db_threads = 2` rewrites text spuriously.
  - Log a per-fact "verified unchanged" event.
- **Experiments.** Evo workload, no-evidence and evidence variants:
  - policies: nomem, stale, invalidate, refresh-column, refresh-table;
  - 3 orders.
- **Metrics.**
  - Output tokens, LLM s, EX;
  - dependency-stale and content-invalid facts shown per question;
  - poisoned-join answers;
  - maintenance ms per change;
  - spurious refreshes (text changed while content did not).
- **Expected result.** The saving is kept. Poisoned joins fall to 0. Spurious refreshes fall to 0 after the determinism fix. Table-level and column-level granularity differ little in time on this workload (about 2.5 facts affected per change).
- **Risk.** Low. Verified memory derives fewer facts (0.6–0.8 per question), so the absolute maintenance effect may shrink.
- **Cost.** About 30 runs (5 policies × 2 evidence settings × 3 orders) × 0.3–0.8 L4-h ≈ 10–25 L4-h ≈ **$4–10**.
- **Dependencies.** None. Code only, then GPU.
- **Novelty.** This closes the project's own gap. Neighbours verify (Crystallization, Tk-Boost [R]) or maintain (Tether, PACMI [R]), never both on executed SQL.
- **Feeds.** P1.1, and it is the baseline for P1.2.

#### RM2. Predicate-level incremental maintenance with lineage derived from probe SQL, plus silent-drift audits

- **Hypotheses.**
  - (a) Refined keys cut the false-invalidation rate from 80% (column keys) to ≤ 20% with zero content-invalid facts. Refinements: counting deltas for value facts; polarity keys (insert vs delete) for monotone and anti-monotone facts; predicate regions extracted with sqlglot.
  - (b) Under *unannounced* changes, audits at rate p give stale exposure close to (1−p)/p serves per silent change (Prop. 1b). Lineage audits at submit (Thm 4c) give zero stale positive-lineage facts in submitted SQL.
  - (c) The advantage over flush or column refresh is material only where re-validation is expensive: warehouse-scale defining queries priced in bytes, or interpretive facts that need LLM audits.
- **Method.**
  - For each fact, store Q_f, a result digest and a lineage (columns + predicate region + polarity).
  - On a change, run, in order:
    - (i) static irrelevance (Blakeley et al.; Levy & Sagiv);
    - (ii) counting or DBToaster-style delta evaluation;
    - (iii) refresh or retract.
  - For silent drift: an audit scheduler in `wrap_tool` plus a lineage check before `submit`.
  - Extend the change generator beyond the current 45 deletes, 30 renames and 21 recodes, adding:
    - inserts and updates;
    - selectivity tiers (0.1%, 1%, 10% of rows);
    - distribution shift that leaves defining queries' answers unchanged but moves the gold;
    - schema additions.
  - LiveSQLBench management tasks (EV3) supply agent-issued writes.
- **Experiments.**
  1. **Offline first:** replay `maintain_log.jsonl` with each refinement against the DuckDB replay. Report the false-invalidation rate per refinement and the content-invalid count, which theory predicts is 0.
  2. **Silent-drift simulation:** drop `on_change` for a random share of changes and sweep p ∈ {0.05, 0.1, 0.25, 1}.
  3. **GPU:** column refresh vs predicate refresh vs audited silent drift vs a counter-based retirement baseline (Reasoning-Contraction style), × 2 orders.
  4. **Warehouse:** re-price maintenance in bytes at 1× and 1000× scale (warehouse model).
- **Metrics.**
  - False-invalidation rate;
  - stale serves per 10k questions;
  - audit DB time and bytes;
  - output tokens, EX;
  - maintenance cost per change in ms and $.
- **Expected result.**
  - (a) holds offline.
  - (b) matches the geometric prediction.
  - (c) is the honest finding: at BIRD scale, refresh already makes false invalidations cost about 4 ms each, so predicate-level keys buy nothing there. Their value appears at warehouse scale and for expensive (interpretive) facts. The paper should lead with the guarantee and the silent-drift result, not with seconds saved.
- **Risk.** Medium:
  - aggregate facts need careful delta rules;
  - synthetic drift may be called unrealistic (mitigate with LiveSQLBench writes and "business-rule drift" in LiveSQLBench-Large [R]);
  - reviewers may see the guarantee as classical. That is intended: the contribution is that agent memory *admits* classical maintenance once lineage comes from SQL.
- **Cost.** Offline $0; GPU about 8 runs ≈ **$3–8**.
- **Dependencies.** RM1. EV3 for agent-issued writes, which is optional.
- **Novelty.**
  - vs Tether / PACMI [R]: LLM-declared dependencies; their failure mode is the missed dependency.
  - vs Invalidation Contracts [R/S]: version stamps on API responses.
  - vs Reasoning Contraction [R]: answer-level notices, noisy outcome verifiers.
  - vs MemForest [S]: LLM views rebuilt from children, without an incremental rule.

  Ours derives lineage mechanically from probe SQL and inherits sound and complete-ish IVM. As far as I found, this has not been done for agent memory.
- **Feeds.** P1.2 (main result), TH1 (R1).

#### TT2. Memory-conditioned native thinking

- **Hypotheses.** On a native reasoning model (Qwen3-8B, the same weights with thinking on or off):
  - (H1) Certified memory shortens native thinking per step by ≥ 30% at later question positions. The position slope is the signature of reuse.
  - (H2) Gating native thinking per step on uncertainty and **memory coverage** recovers ≥ 80% of thinking-on's accuracy at ≤ 40% of its reasoning tokens. Memory coverage means "are the facts this action needs already certified".
  - (H3) For SQL agents, thinking-on may not beat thinking-off at all. That would be the 7B finding ("thoughts do not buy accuracy") reproduced on a model built to think.
- **Method.** The five arms T0–T4 of `generality.md` §2.4, plus:
  - **T5, coverage-gated thinking:** draft the action with thinking off, extract its lineage (tables, columns, joins, values) with the RM2 parser, and enable thinking only if some lineage item is not certified in memory or the probe is uncertain;
  - **T6, per-role thinking budgets:** `thinking_token_budget` set per step role from design-split quantiles.
- **Experiments.**
  - A 30-question pilot to validate stop strings and prefill under the think template.
  - Then 200 fresh BIRD questions and 180 LiveSQLBench tasks, × 7 arms, 1 order, then 2 more orders for the frontier arms.
- **Metrics.**
  - Reasoning tokens and content tokens separately;
  - EX;
  - reasoning tokens by step role and by question position;
  - loop rate;
  - Pareto frontier and reasoning elasticity.
- **Expected result.** H1 likely holds: the model stops re-deriving schema facts in thought. H2 is plausible at 60–80% recovery. H3 is a coin flip, and either outcome is publishable.
- **Risk.** Medium-high:
  - ReAct text protocol vs `<think>`: stop strings inside thinking; prefill duplicating `<think>`;
  - greedy decoding with thinking may loop;
  - the probe and the thinking call stop sharing a prefix, so the probe costs more.

  Fallback: move to the tool-calling API. That is a reported harness change.
- **Cost.** About 15–25 L4-h ≈ **$8–15**.
- **Dependencies.** X2; RM1 for certified memory; RM2's lineage parser for T5 (a simple column/table extractor suffices at first).
- **Novelty.**
  - ENGRAM-R [F] shows memory lets reasoning models "think less" (−75% reasoning tokens on LoCoMo), but in conversational QA without tools or a database.
  - STEPGATE [R] gates on uncertainty, not on memory coverage.
  - The BudgetMem / TAG line [S] routes memory processing or gates memory consultation, not reasoning on memory misses.
  - Deochake & Mukhopadhyay [R] compare reasoning and non-reasoning models on warehouse cost, not per-step thinking.

  I found no work that gates native thinking on certified-memory coverage in a tool-using agent.
- **Feeds.** P2.1 (headline); P1.2 (generality).

#### EV2. Model and scale generality

- **Hypothesis.**
  - The cost reduction from memory plus thought removal generalizes, with output tokens −60% or more vs each model's baseline.
  - Its accuracy effect depends on size: the gap between thinking and not thinking shrinks or grows with scale. That is the "reasoning elasticity across sizes" item from review Set 1.
- **Method.** The 4-config matrix of `generality.md` §3, on BIRD-fresh and LiveSQLBench:
  - M2 Qwen3-8B with thinking off;
  - M3 Qwen2.5-Coder-32B bf16 on G4 spot;
  - plus Qwen3-32B with thinking on/off on G4;
  - plus Qwen2.5-Coder-3B as a small point.
  - UGT is re-calibrated per model on its design split (with TT1's procedure).
- **Experiments.** 4 configs × 2 benchmarks × 4 models, and 2 extra orders for the frontier configs.
- **Metrics.** The same as EV1, plus elasticity curves across sizes and $/1k per hardware type.
- **Expected result.**
  - Token reductions transfer.
  - The 32B model is more accurate everywhere, with a similar percentage saving.
  - The UGT gain over nothink shrinks at 32B, because the probe is more confident and fewer steps are gated.
- **Risk.** Medium:
  - G4 spot availability; the A100-80 is the fallback;
  - the LiveSQLBench accuracy floor for small models, about 10% (generality §5).
- **Cost.** About 20–25 L4-h plus about 8–12 G4-h ≈ **$30–45**.
- **Dependencies.** X2, EV1 (frozen configs), EV3 (LiveSQLBench adapter).
- **Novelty.** None on its own. It is the reviewer-mandated generality evidence for P1.2 and P2.x.
- **Feeds.** P1.2, P2.1, P2.2.

#### OP1. A cost-based per-step reasoning optimizer

- **Hypothesis.** A per-step optimizer over {act from memory, verify then act, gated think, explore, stop} reaches ≥ UGT accuracy at ≤ 150 output tokens per question (nothink + 25%). Its components:
  - learned token-cost estimates (a Poisson regressor; the existing remaining-time model has 13.2 s error vs 17.3 s for a constant);
  - correctness estimates from TT3 probes;
  - a λ-sweep.

  Its λ-sweep should strictly dominate the three v5 frontier points.
- **Method.**
  - **OP1a, offline (no GPU):**
    - a per-question oracle between `v5_nothink_mem_ngram`, `v5_mem_ngram` and `v5_ugt_ngram` (an upper bound);
    - a learned per-question router (EllieSQL-style) with design-split cross-validation;
    - a LIMBO-style bandit.
  - **OP1b, online:** the per-step optimizer.
    - Plan costs come from the token regressor trained on X1's corpus, not on the 98 design questions.
    - Benefit comes from calibrated P(correct | plan, state).
    - Decision rule: minimize E[tokens] + λ·(1 − P).
    - Risk control: Learn-then-Test picks λ so that the accuracy drop vs the reference policy is ≤ ε with probability ≥ 1 − δ.
  - Verification plans are costed in warehouse bytes as well as DB ms (warehouse model), so the optimizer's break-even moves with data scale.
- **Experiments.**
  - OP1a on the existing runs.
  - OP1b at 3 λ values × 2 orders on BIRD-fresh, and 1 λ on LiveSQLBench.
  - Baselines: UGT, nothink_mem, the per-question router, the bandit.
- **Metrics.**
  - Pareto hypervolume (EX vs output tokens);
  - regret vs the per-question oracle;
  - estimator calibration (ECE) and cost-estimate error;
  - $/1k under GPU, API and warehouse pricing.
- **Expected result.**
  - OP1a's oracle shows real headroom: the configs' errors are only partly overlapping (combo_ngram orders flip 19% of questions).
  - The learned router captures a third to a half of it.
  - The per-step optimizer beats UGT on tokens at equal accuracy.
  - It beats UGT on accuracy only if TT3 probes are better than the 1-token probe.
- **Risk.**
  - Estimator error; overfitting, mitigated by X1's corpus.
  - Off-policy evaluation: the optimizer changes memory contents and later states.
  - The "prophet" gap may be mostly irreducible (theory R5).
- **Cost.** OP1a $0; OP1b about 8 runs ≈ **$3–8**.
- **Dependencies.** X1, TT1, TT3; RM1 for the "act from certified memory" plan.
- **Novelty.**
  - Abacus [S]: a cost-based optimizer for semantic operator pipelines (quality/cost/latency), not an agent's own steps.
  - LIMBO [R]: per task.
  - ARES and CogRouter [R]: trained effort routers with no reuse or verify plans and no cost model.
  - AMV-Guard [R]: VOI-based verification for safety.
  - CIDR'26 and Kaoudi & Giurgiu [R]: unevaluated visions.

  "Reasoning cardinality estimation" with risk-controlled plan choice appears new.
- **Feeds.** P2.2 (headline).

#### TT5. Self-distillation of terse, memory-conditioned agent trajectories

- **Hypothesis.** A 7B model fine-tuned on its own *correct* trajectories, collected under verified memory with thoughts kept only where the UGT gate fired, reaches UGT accuracy at the cost of no-thoughts. That means about 120–150 output tokens per question, with no probe call. The UGT probe roughly doubles prompt tokens (8,324 vs 4,821 per question), which matters under API billing. The model also learns to rely on certified memory facts.
- **Method.**
  - Run X1's data engine on BIRD-train with memory on.
  - Rejection sampling: k = 4 samples per question at temperature 0.7, keep execution-correct trajectories, remove near-duplicates.
  - Training arms:
    - (A) **SFT-terse:** thoughts only at gated steps;
    - (B) **SFT-full:** all thoughts, as a control;
    - (C) **on-policy self-distillation** in the style of CRISP [F]: the teacher is the same model prompted "be concise" (or prompted with the gate decision), the loss is per-token reverse KL, and training runs on the student's own multi-turn rollouts;
    - (D) **SFT without memory in context:** does the model internalize database facts, which would harm under change, or only the terse *style*?
  - LoRA first, full fine-tuning if LoRA saturates.
- **Experiments.**
  - Evaluate on BIRD-fresh (EV1 split) and LiveSQLBench (out of distribution).
  - Run under change (the evo workload) to test that a fine-tuned model still *defers* to refreshed memory rather than to memorized facts.
- **Metrics.**
  - Output tokens, EX, steps;
  - stale-fact use under change: the share of answers using pre-change names or values that memory had already refreshed;
  - probe calibration after training.
- **Expected result.**
  - (A) and (C) cut tokens to about nothink level while keeping most of UGT's accuracy, with a gain of +2–5 over prompted nothink.
  - (D) shows measurable memorization of BIRD-train facts, which does not transfer to dev databases (different databases), so it is harmless there.
  - The evo test is the important safety result.
- **Risk.** Medium:
  - Qwen2.5-Coder likely saw BIRD train in pretraining, so gains may partly be contamination. Use LiveSQLBench (2025+ data) as the clean check.
  - STaR-style self-training can amplify the model's own systematic errors (join paths are the largest error class).
- **Cost.**
  - Generation: 9.4k questions × 4 samples ≈ 15–20 L4-h ($6–8).
  - SFT: 4 arms × 3–5 G4-h ($20–35).
  - Evaluations: $5–10.
  - Total **$40–80** with ablations.
- **Dependencies.** X1, RM1, EV1 (frozen eval), TT1 (gate definition).
- **Novelty.**
  - CRISP [F]: concise self-distillation on math (single turn), −56% tokens on MATH-500 for Qwen3-14B.
  - D-CORE [S]: self-distillation for tool-use task decomposition.
  - SQL-Trail [F]: multi-turn RL with an adaptive turn budget.
  - Ada-SQL [R]: RL over reasoning mode and token budget.

  Distilling *gated, memory-conditioned* terse trajectories in a multi-turn database agent, and testing deference to maintained memory after fine-tuning, was not found.
- **Feeds.** P2.3.

#### EV3. Second and third benchmarks

- **Hypothesis.** The cost results transfer to LiveSQLBench-Lite (SQLite: 18 databases, 15 tasks each, a hierarchical knowledge base, management/CRUD tasks) and to Spider 2.0-Lite local (135 questions, 30 databases). The interpretive knowledge base and the agent-issued writes make LiveSQLBench the natural test bed for RM3 and RM2.
- **Method.** The adapter plans in `generality.md` §1.3 and §1.1:
  - `prepare_livesql.py`;
  - a `lookup_knowledge` tool and a `kb_upfront` reference;
  - parity checks;
  - `score_livesql`;
  - `score_spider2`.

  Mini-Interact (the same databases plus `ask_user`) comes later, as a stretch goal.
- **Experiments.** The 4 headline configs × M1/M2/M3, plus `kb_tool` vs `kb_upfront`.
- **Metrics.** As EV1. On LiveSQLBench, report knowledge-base lookups per question as a new step role.
- **Expected result.**
  - LiveSQLBench gives about 10% EX for the 7B (floor risk) but clean cost results.
  - Spider 2.0-Lite local tests thinking-time mechanisms, not cross-question reuse (median 3 questions per database).
- **Risk.**
  - Accuracy floor.
  - Gold by email: **a team member must send** the LiveSQLBench gold request.
  - DuckDB parity exclusions. Fallback: `--engine sqlite`.
- **Cost.** **$10–20** across models.
- **Dependencies.** None for the adapters. X2 for the M2 runs.
- **Novelty.** None on its own. Generality evidence, plus the substrate for RM2/RM3.
- **Feeds.** P1.2, P1.3, P2.x.

#### RM3. Interpretive facts with anytime-valid certification

- **Hypothesis.** Interpretive mappings, such as "SNQI = SnrRatio − 0.1·|NoiseFloorDbm|" or "urgent ⇒ priority = 1", can be admitted with a time-uniform guarantee: P(ever publishing a mapping whose true confirmation rate is below τ) ≤ δ. This needs three things:
  - a betting confidence sequence (Waudby-Smith & Ramdas);
  - a union bound over candidates;
  - a holdout stream that removes self-confirmation bias (theory Prop. 6c).

  Certified mappings keep most of the no-evidence memory gain (+7.3 on BIRD; to be measured on LiveSQLBench with the knowledge base hidden) with poisoning near 0. The current Wilson gate publishes after two confirmations (theory Prop. 6a) and does not.
- **Method.**
  - The confirmation event is tied to an *exact* check, not to the agent's habit (theory §R6, "what breaks it"):
    - execution agreement between the SQL with the mapping and the knowledge-base definition (LiveSQLBench);
    - or design-split evidence (BIRD no-evidence).
  - Hide the published note with probability h = 0.2 for unbiased retraction tests.
  - Charge each audit at the measured token cost.
- **Experiments.**
  - Offline replay of `InterpretiveMemory.task_end` over existing no-evidence runs (the θ₀ stream).
  - GPU:
    - BIRD no-evidence × {facts only, + uncertified mappings, + Wilson gate, + confidence-sequence gate};
    - LiveSQLBench with the knowledge base hidden or as a tool;
    - an injected wrong-mapping test.
- **Metrics.**
  - Precision of published mappings vs gold;
  - empirical false-publication rate vs δ;
  - EX, output tokens, audit cost;
  - time to publication (the price of validity).
- **Expected result.**
  - The confidence-sequence gate is slower to publish (a few more confirmations) but has false publication ≤ δ.
  - The Wilson gate's precision is visibly lower offline.
  - On LiveSQLBench, certified definitions cut repeated knowledge-base lookups.
- **Risk.** Medium-high:
  - few observations per mapping (15 tasks per database);
  - the exact confirmation event may rarely be available;
  - questions are clustered and not exchangeable.
- **Cost.** Offline $0; about 8 runs ≈ **$3–8**.
- **Dependencies.** RM1, EV3, TH1 (R6).
- **Novelty.**
  - Reasoning Contraction [R]: exact verifiers only; noisy verifiers are its stated future work.
  - E-valuator [S]: e-processes for trajectory failure detection, not memory admission.
  - A-MAC and MemGuard [S]: admission with fixed thresholds.
  - Tk-Boost [R]: mines knowledge without certifying or retiring it.

  Anytime-valid admission *and* bias-corrected retirement of non-executable reasoning artifacts appears new.
- **Feeds.** P1.3; MA2 (quarantine).

#### TT1. Risk-controlled UGT thresholds

- **Hypothesis.** Conformal risk control gives a per-question marginal disagreement guarantee (E ≤ α), and LTT gives a high-probability selective-risk guarantee. A held-out shadow run on the *deployed* state distribution confirms coverage. At α = 0.05, CRC permits more gating (τ = 0.6 for run_sql) than the deployed τ = 0.85 (theory R3), saving tokens.
- **Method.**
  - Add CRC and LTT (fixed-sequence, high → low) to `calibrate_ugt.py`.
  - Shadow mode inside `v5_ugt_ngram`: for 10% of gated steps, also generate the thinking turn without using it.
- **Experiments.** Calibrate on design; deploy at α ∈ {0.02, 0.05, 0.10}; held-out probe run; coverage test.
- **Metrics.** Realized marginal and selective disagreement vs α; output tokens; EX.
- **Expected result.** Coverage holds for the first gated step and is approximately right later. The disagreement-to-accuracy link is weak, as theory warns.
- **Risk.** Low. Feedback covariate shift is the stated caveat.
- **Cost.** About 2–4 L4-h ≈ **$1–2**.
- **Dependencies.** None. Reused by TT2, OP1 and EV2.
- **Novelty.** An application of CRC/LTT [R]. Conformal Thinking [R] does risk-controlled stopping of reasoning, and KnowNo [R] builds conformal next-action sets. The novelty is the agent and memory setting plus the shadow-mode shift check. It is incremental, but cheap, and it makes P2.1's guarantee honest.
- **Feeds.** P2.1, OP1, TH1.

#### TT3. Hidden-state probes and optimal stopping

- **Hypothesis.**
  - Linear probes on hidden states at the action token predict three things better than the 49 behavioural features (p_up AUC 0.77):
    - p_up (continuing fixes a wrong fallback);
    - final correctness;
    - next-action uncertainty.
  - Target AUC ≥ 0.85.
  - A Longstaff–Schwartz continuation-value policy then saves ≥ 20% of LLM time at ≤ 0.5 points of accuracy loss, vs 10% for LoopStop and 14.8% for learned + LoopStop.
  - A probe that replaces the 1-token next-action call removes UGT's doubled prompt tokens.
- **Method.**
  - Replay prompts through HF transformers (a prefill-only sidecar) to extract residual-stream states at chosen layers, on existing traces and X1's corpus.
  - Train probes with database-grouped cross-validation.
  - Fit the continuation value Q_t by backward regression (theory R5b).
  - Online: a probe served alongside vLLM. Check whether the vLLM version supports returning hidden states; otherwise run a sidecar at extra cost.
- **Experiments.**
  - Offline: probe AUCs; the replayed stopping frontier; a "doomed from the first step" early abort.
  - Online: 2 runs (stop policy; probe-gated UGT).
- **Metrics.**
  - AUC and calibration;
  - savings vs accuracy loss;
  - the gap to the prophet bound (28.5%);
  - probe latency overhead.
- **Expected result.** Probes beat behavioural features for p_up (Doomed-from-the-Start [S] reports hidden states informative from round 1, where behaviour is near chance). Stopping savings rise to about 18–22%.
- **Risk.**
  - Probes may not transfer across memory states or models.
  - Serving integration may cost more than it saves on a 7B model.
- **Cost.** Extraction about 15–30 L4-h ≈ $6–12, plus online runs ≈ **$8–15**.
- **Dependencies.** X1.
- **Novelty.**
  - Doomed from the Start [S]: a probe cascade for episode abort, on TextCraft-type tasks.
  - LatentRefusal [S]: probes for answerability in text-to-SQL, before generation.
  - STEPGATE [R]: output-level uncertainty.

  Step-level continuation-value stopping from hidden states in a SQL agent, with a Snell-envelope analysis, was not found.
- **Feeds.** P2.2; OP1's benefit model.

#### MA1. Consistency models for the shared fact board

- **Hypothesis.** The stale-read rate under k-bounded staleness follows Prop. 4a (≈ π_f·q_f·(k−1)/2). Lineage validation at commit time makes stale *positive-lineage* facts in submitted SQL zero for any k (Thm 4c). Steering facts, such as "no column X" or old value lists, escape commit-time validation and need k = 0. At current costs k* < 1 (the square-root law), so synchronous invalidation is optimal; k > 0 pays only when re-validation is priced in warehouse bytes or LLM audits.
- **Method.**
  - Each fact carries valid-from/valid-to sequence numbers.
  - Agents read a snapshot at task start.
  - Policies: strong, k ∈ {2, 8}, eventual, and eventual + commit validation.
  - Agents are concentrated on 2–3 databases to create contention.
  - The change stream is interleaved at 3 rates.
- **Experiments.**
  - Offline: simulate k-policies on `evo_stale`'s shown facts and measure what share of invalid exposures lies in L(pred_sql).
  - GPU: 8 agents × 3 change rates × 5 policies, 1 order.
- **Metrics.**
  - Board hit rate;
  - stale reads per 10k (positive lineage vs steering);
  - EX, output tokens;
  - blocking time;
  - fit of the predicted vs measured staleness curve.
- **Expected result.**
  - The predictions fit.
  - Commit validation removes lineage staleness.
  - Steering staleness is the residual and motivates k = 0 for negative facts.
  - The sharing gain stays modest (5–15%).
- **Risk.** Low contention (medium), mitigated by concentration. The pilot data are not in the repo; recover them (audit R5) or re-run.
- **Cost.** About 15 short runs ≈ 4–10 L4-h ≈ **$2–5**.
- **Dependencies.** RM1, RM2 (lineage), recovered or re-run scope-3 references.
- **Novelty.**
  - Token Coherence [R]: MESI, simulation only.
  - Khan [S]: anomaly catalogue, TLA+, pilot.
  - Planfence [R]: currency checked before action, without a cost trade-off.
  - Yu et al. [R]: position paper.

  The first *measured* consistency/efficiency trade-off for shared reasoning memory over a live database, as far as found.
- **Feeds.** P3.1.

#### MA2. Poisoned-fact robustness with adaptive adversaries

- **Hypothesis.**
  - Exact verification admits 0% of random and false-join facts (the s6 table).
  - An *adaptive* adversary who crafts facts that pass the verifier can still poison. Examples: joins on dirty data that pass uniqueness and ≥ 90% containment; values that exist but sit in the wrong column; plausible interpretive mappings.
  - Provenance quorum (k independent agents must derive a fact) plus RM3 certification bounds the damage at a measurable cost.
- **Method.**
  - Adversary classes: random; plausible-wrong (passes "returns a row"); verifier-aware (passes the key-join check); Byzantine agent (high publication rate); interpretive poisoning.
  - Defences: verify off/on/strict; quorum k ∈ {1, 2, 3}; RM3 certification; quarantine with a holdout.
- **Experiments.** s6 extended: 8 agents × adversary class × defence, on 3 databases. Two seeds for the adversary's fact choice.
- **Metrics.**
  - Admission rate;
  - spread (questions exposed);
  - EX loss on exposed questions;
  - the token and latency cost of each defence;
  - time to retraction.
- **Expected result.** Exact checks stop classes 1–2 completely. Verifier-aware poisoning gets through strict verification at a low rate; quorum cuts it further at a cold-start cost. That is a clean "defence cost vs robustness" curve.
- **Risk.** Low–medium. The adversary model must be realistic enough for a security reviewer. Cite MINJA [R/S] (98.2% injection success on unverified memory) as the threat baseline.
- **Cost.** **$3–6**.
- **Dependencies.** s6 results; RM1; RM3 for interpretive poisoning.
- **Novelty.** MINJA [R] attacks unverified memory. The governance papers [S] argue for selection regimes without measurements. Execution-verified admission tested against verifier-aware adversaries appears new.
- **Feeds.** P3.2.

#### TH1. Consolidated guarantees for materialized reasoning

- **Hypothesis.** Results R1–R6 of `theory.md` plus three new results give a coherent formal layer for T1–T3, with each statement validated on the project's own data:
  - (a) a **reuse-capacity bound**: the maximum token saving from reuse is at most the measured share of re-derivation plus thought tokens, so 27% + 64% overlapping. This explains why the stack plateaus near −80%;
  - (b) an **audit lower bound** for silent drift with exact verifiers, contrasted with Reasoning Contraction's Θ for noisy verifiers;
  - (c) layout optimality *with insertions* (Thm 2b), generalized to grouped facts.
- **Method.** Proofs, plus the offline validations listed in theory.md for each result. Prefer short, checkable statements over generality.
- **Experiments.** All offline: maintain logs, `step_dataset.csv.gz`, design probes, and replays.
- **Metrics.** Predicted vs measured quantities: false invalidation, stale serves, coverage, staleness curves, stopping gap.
- **Expected result.** Most statements validate. The R3 and R5 caveats (feedback shift; prophet gap) remain open problems worth stating.
- **Risk.** Medium. A theory reviewer may find the results "classical results applied". The defence is that the application is new and that the validations are real.
- **Cost.** $0.
- **Dependencies.** RM2, TT1, TT3, MA1, RM3 for the validation data.
- **Novelty.** As in theory.md: built on Blakeley et al., Gupta–Mumick–Subrahmanian, Levy–Sagiv, CRC/LTT, PBS, Kung–Robinson and Waudby-Smith–Ramdas [R]. A separate theory paper is optional. The main use is as sections of P1.2, P1.3, P2.2 and P3.1.
- **Feeds.** P1.2, P1.3, P2.2, P3.1.

#### RM4. Zipf workloads, certified answer-level reuse, and the certification-load law

- **Hypotheses.**
  - On workloads with a heavy head of repeated or paraphrased questions:
    - an answer cache keyed by canonical intent and invalidated by RM2 lineage serves more than half of questions at about 0 LLM tokens with 0 stale answers under announced change;
    - a similarity-threshold semantic cache serves stale answers under change.
  - The share of questions that still need live reasoning follows Reasoning Contraction's κ_s·Θ^(1−1/s) law [R] only for interpretive facts. For exactly verified facts, Θ is vacuous (theory R1).
- **Method.**
  - `make_zipf_workload.py` with execution-checked paraphrases, s ∈ {0.6, 1.0, 1.4}, × 2 change rates.
  - Caches compared:
    - a semantic cache (vCache-style);
    - an intent-signature cache (LLMSigCache-style [S]);
    - fact memory;
    - fact + answer cache with lineage invalidation.
  - Also run the matched-budget granularity comparison here: facts vs AWM workflows vs ReasoningBank strategies vs traces, at 1k/2k/4k-character prefixes. This was G9; the anchoring rate is the new measurement.
- **Metrics.** Hit rate, stale answers per 10k, output tokens per question, EX, the share needing live reasoning vs the predicted curve, anchoring rate.
- **Expected result.**
  - Answer reuse dominates on heavy heads.
  - The semantic cache's stale rate under change is non-zero and grows with the change rate.
  - Verified facts win at matched budget for a 7B model; traces anchor.
- **Risk.**
  - Paraphrase quality.
  - Reviewers may call Zipf over BIRD artificial; motivate it with the skew data in [S].
- **Cost.** About 12 short runs ≈ **$3–8**.
- **Dependencies.** RM1, RM2.
- **Novelty.**
  - LLMSigCache [S]: intent-signature caching with time-window freshness, not an agent, no lineage.
  - vCache [R]: per-entry error bounds, no freshness.
  - Reasoning Contraction [R]: Zipf law tested on KBQA and code only.
- **Feeds.** P1.4, P1.2.

#### SY1. Speculative decoding with draft heads trained on agent traces

- **Hypothesis.**
  - An EAGLE-3 draft head trained on X1's agent traces raises mean accepted length on agent steps (SQL, tool-call boilerplate, schema identifiers) over:
    - n-gram decoding (1.74× at batch 1, 1.41× at batch 8);
    - a generic EAGLE-3 head.
  - Target: 2.0–2.5× at batch 1 and 1.5–1.8× at batch 8.
  - Drafts retrieved from memory (REST-style, from earlier SQL and the memory block) add to it.
- **Method.**
  - Train with the vLLM speculators / TorchSpec tooling [S] on about 50–100M tokens of agent traces.
  - Compare: n-gram; suffix decoding, if it installs on a newer vLLM; generic EAGLE-3; agent-trained EAGLE-3; agent-trained EAGLE-3 + retrieval drafts.
  - Measure acceptance by step role.
- **Experiments.** Headline configs × decoders, at batch 1 and batch 8, on BIRD-fresh and LiveSQLBench.
- **Metrics.** Accepted length, tokens/s, LLM s/q, $/1k; zero token change (lossless check).
- **Expected result.**
  - Gains are largest for thought-heavy configs.
  - For `nothink_mem` (output mostly SQL), n-gram is already strong and the trained head adds about 10–20%.
  - **Speculation saves no tokens, so it is worth nothing under API billing.** Say this up front.
- **Risk.**
  - A vLLM upgrade (0.31 → 0.34) breaks comparability; re-baseline.
  - Training data mismatch after TT5 changes the policy; retrain the head per policy.
- **Cost.** Head training about 1 A100-80 day (≈ $45–75 spot), plus evaluations ≈ **$60–100**.
- **Dependencies.** X1; EV1 (frozen configs).
- **Novelty.**
  - EAGLE-3/3.1 [S] is general-purpose, and my search found no agent-trace-trained heads or acceptance analysis on agent traces.
  - Speculative tool execution [S] targets tool interruptions.
  - REST/RASD [S] were evaluated partly on NL2SQL, but with no agent and no step roles.
- **Feeds.** P2.4.

#### TT6. Multi-question RL with a token and step cost penalty

- **Hypothesis.**
  - RL in *multi-question episodes* learns to exploit certified memory, skipping exploration when facts are certified, beyond what prompting or SFT achieves. In these episodes, memory persists across a database's question stream, so reuse is part of the state.
  - The reward is EX − λ·(output tokens/100) − μ·steps.
  - The λ-sweep traces a frontier that dominates the training-free and TT5 points.
- **Method.**
  - Multi-turn GRPO in an open RL framework that supports tool environments, with our harness as the environment.
  - SFT initialization from TT5.
  - Episodes of 8–16 questions per database.
  - Memory maintained by RM1, and a change stream injected in some episodes, so the policy learns to defer to refreshed facts.
  - Guard against reward hacking (early empty submits) with an EX gate and a minimum-evidence rule.
- **Experiments.**
  - 3 λ values × {with, without memory in state}, on Qwen2.5-Coder-7B.
  - The best λ on Qwen3-8B with thinking.
  - Evaluation on BIRD-fresh, LiveSQLBench, and the evo workload.
- **Metrics.**
  - Pareto (EX vs tokens);
  - memory-use rate;
  - stale-fact use under change;
  - training cost to reach the frontier.
- **Expected result.** A modest frontier shift: +2–4 points at equal tokens, or −20–30% tokens at equal EX vs TT5. The key qualitative result is learned trust in certified memory.
- **Risk.** High:
  - RL instability;
  - cost overruns;
  - contamination;
  - a crowded area (SQL-Trail, Ada-SQL, ReToolSQL, SQL-R1, Schema-R1).

  The persistent-memory, multi-question episode is the differentiator; if it does not matter, the project is incremental.
- **Cost.** 4–6 runs × 1–2 A100-80 days ≈ **$400–900**, the largest item. Gate it behind TT5 and OP1.
- **Dependencies.** X1, TT5, RM1, OP1 (cost model for reward calibration).
- **Novelty.**
  - SQL-Trail [F]: multi-turn RL with an adaptive turn budget, single-question episodes, no reported token figures.
  - Ada-SQL [R]: reasoning mode + budget, −65% output tokens.
  - ReToolSQL [S].
  - L1/LCPO [S]: length-controlled RL.
  - SQL-R1 and Schema-R1 [S]: length rewards.
  - BAP-SQL [F]: budget-aware observation planning, −4.5% to −5.0% tokens.

  My searches found no RL with persistent, maintained cross-question memory in the state.
- **Feeds.** P2.3.

#### EV4. ReuseBench: a benchmark for reasoning reuse under repetition, data change and concurrency

- **Hypothesis.** No public benchmark measures cross-question reuse with data change, gold rewritten per version, and concurrent agents. Generality §1.6 found the nearest neighbours to be within-session or conversational.
- **Method.**
  - **Databases:** BIRD train and dev, LiveSQLBench.
  - **Question streams:** natural order, shuffled orders, Zipf with paraphrases.
  - **Change streams:** deletes, inserts, updates, renames, recodes, distribution shift, business-rule drift, each announced or silent; gold rewritten and execution-checked per version (extending `changes_v1.json`).
  - **Concurrency:** k-agent schedules.
  - **Metrics:** output tokens, $/1k (GPU, API and warehouse views), stale answers per 10k, EX.
  - **Reference implementations:** none, semantic cache, AWM, ReasoningBank, fact memory, maintained memory.
  - A leaderboard and harness with a mock-LLM CI.
- **Experiments.** Reference implementations × 3 models; validation of gold rewrites by two annotators on a sample.
- **Metrics.** The benchmark's own, plus inter-annotator agreement on the rewritten gold.
- **Expected result.** A reusable artifact that makes P1.2 and P1.3 easy to compare against. D&B tracks value these highly.
- **Risk.**
  - Large human effort (gold rewriting).
  - Licence compliance: BIRD and LiveSQLBench are CC BY-SA, so share-alike applies.
- **Cost.** **$100–200** GPU. The main cost is 8–12 person-weeks.
- **Dependencies.** RM2 (change generator), RM4 (Zipf), EV3, MA1 (concurrent schedules).
- **Novelty.**
  - EnterpriseMem-Bench [R]: within-session memory.
  - STALE [R]: conversational implicit conflicts.
  - LiveSQLBench-Large [R]: business-rule drift without per-version reuse metrics.
  - DySQL-Bench [R]: CRUD, multi-turn.
- **Feeds.** P1.4.

#### RM5. Cross-database transfer of verified facts

- **Hypothesis.**
  - *Structural* facts transfer to a new database through schema matching on names, types and value profiles, admitted only after the same execution check on the target. Examples: date-format conventions, code-to-label table patterns, key-join patterns.
  - Transfer cuts first-k-question tokens by ≥ 30% and moves memory break-even from question 1–3 to question 0.
- **Method.**
  - Fact translation through a schema matcher.
  - Candidate source databases from BIRD-train's 69 databases.
  - Schema-perturbed clones (renamed columns, recoded values) for controlled similarity.
  - Contrast with SQL-Exchange-style query mapping as in-context examples.
- **Experiments.** Cold-start curves on dev databases: no transfer, verified transfer, unverified transfer, mapped examples.
- **Metrics.** Tokens over the first 5 questions, EX, the share of translated facts that pass the check, harmful transfers.
- **Expected result.** Small gains on natural BIRD pairs (few similar schemas) and large gains on perturbed clones. Honest framing: "transfer works when schemas are related, and verification makes it safe".
- **Risk.** High: the benchmark has too few related schemas, and clones are artificial.
- **Cost.** **$5–10**.
- **Dependencies.** X1, RM1.
- **Novelty.**
  - SDAM [S]: names cross-database memory generalization as future work.
  - Crystallization [R]: cards from another database are −6.7 pp, and foreign cards alone do not help.
  - SQL-Exchange [S]: maps queries across schemas as in-context examples, with no verification and no memory.
- **Feeds.** A section of P1.2, or a standalone short paper.

#### EV5. API models: cost-model validation and the native effort knob

- **Hypothesis.**
  - The token-priced cost model predicts real API bills within ±10% from token counts.
  - Context-rewriting mechanisms (`mask_obs`) cost *more* under explicit cache-write pricing (Claude: 1.25× / 2× writes).
  - Memory-in-prefix gains more under API billing than on a GPU.
  - The native "effort" setting of frontier models gives a reasoning-elasticity curve at scale.
- **Method.**
  - `rr/llm_anthropic.py` with the official SDK, and recorded calls.
  - Claude Haiku 5.5 (explicit cache) and DeepSeek flash or gpt-5.4-nano (automatic cache).
  - 200 fresh questions per benchmark.
  - Effort levels on one mid-tier model.
- **Known limits** (generality §2.3):
  - no temperature control on recent Claude models, so repeats are needed;
  - no logprobs or prefill, so no_thoughts and UGT do not port.
- **Experiments.** C1/C2 × cache on/off × 2 providers; 3 effort levels × C2.
- **Metrics.** Predicted vs billed $, EX, tokens by type.
- **Expected result.** The model predicts bills well. Rankings change: speculation drops out, and prefix memory rises.
- **Risk.** Low–medium: API behaviour changes, and there is no greedy decoding.
- **Cost.** **$30–150 API**. The upper end includes effort sweeps on a mid-tier model.
- **Dependencies.** EV1 (frozen configs); an API key from the team.
- **Novelty.**
  - "Don't Break the Cache" [R] evaluates prompt caching for agentic tasks.
  - Deochake & Mukhopadhyay [R] compare warehouse cost.

  Ours checks a two-sided (LLM + warehouse) cost model against real bills.
- **Feeds.** P2.2, P1.2.

#### SY2. Grammar- and schema-constrained decoding driven by maintained memory

- **Hypotheses.**
  - (a) Constraining the ReAct action format and SQL identifiers to the catalog plus certified memory removes identifier hallucination. Identifier errors are part of value_mismatch (11–18 wrong answers per run) and of wrong_tables.
  - (b) Jump-forward decoding over forced tokens (`Action: run_sql`, quoted identifiers) cuts decoded tokens by 5–15%.
  - (c) The constraints must be *maintained*: a rename invalidates the grammar the same way it invalidates facts.
- **Method.**
  - XGrammar(-2) [S] via vLLM structured outputs.
  - An identifier grammar regenerated on change, from RM1's catalog facts.
  - Value literals are left unconstrained, or constrained only to certified example values, as an ablation.
- **Experiments.** nothink_mem and ugt × {free, format-only, format + identifiers, + values}, on BIRD-fresh and the evo workload.
- **Metrics.** Format errors, wrong-identifier rate, EX, decoded tokens, throughput overhead.
- **Expected result.**
  - Format errors are already near 0 (0–13 steps per run), so (a)'s accuracy effect is small, about +1–2 points.
  - (b) gives a modest token cut.
  - (c) produces a nice correctness story on the evo workload.
- **Risk.**
  - The 10–17% throughput overhead reported independently [S] may cancel (b).
  - Over-constraining blocks valid SQL (CTE aliases, dialect functions).
- **Cost.** **$3–5**.
- **Dependencies.** RM1.
- **Novelty.**
  - PICARD [S]: parser-constrained decoding for fine-tuned T5 on Spider, with a static schema.
  - XGrammar-2 [S]: dynamic agent schemas, but tool schemas only.

  Constraints derived from, and maintained with, the agent's verified memory are new.
- **Feeds.** P2.4.

#### MA3. Cooperative cold-start exploration and single-flight

- **Hypothesis.**
  - When k agents start on a *new* database, partitioning exploration cuts the team's total cold-start tokens over the first N questions by 20–40%. Each agent describes and probes an assigned schema region and publishes verified facts.
  - Single-flight coalescing of in-flight identical derivations adds a little on top.
  - The steady-state gain is about 0, consistent with the 15% simulation upper bound.
- **Method.** An exploration-assignment policy (tables ranked by expected use from question text) plus the single-flight board, with τ ∈ {0, 200, 1000} ms.
- **Experiments.** 8 agents on fresh databases (LiveSQLBench, BIRD-train) × {private, shared, shared + partition, + single-flight}.
- **Metrics.** Team tokens and wall time to the n-th question; duplicate derivations; EX.
- **Expected result.** A real but cold-start-only gain. Single-flight mainly saves DB time (its own docstring), so it belongs in the warehouse cost view.
- **Risk.** The effect may be small and within noise. Pair it with MA1 rather than publishing it alone.
- **Cost.** **$2–4**.
- **Dependencies.** MA1 infrastructure.
- **Novelty.** Halo and Helium [R] batch at the serving level. Multi-query optimization applied to reasoning subgoals is new in evaluation but conceptually classical.
- **Feeds.** P3.1.

#### TT7. Trained structured or latent thoughts

- **Hypothesis.**
  - Prompted typed thoughts hurt (−8 points). *Trained* structured thoughts may recover UGT accuracy in ≤ 40 tokens per thought. These are short JSON slots: `needed_facts`, `join_path`, `filter_values`, `plan`.
  - Their slots can be checked mechanically against certified memory, which links T2 back to T1: a thought that names an uncertified fact triggers verification.
  - A latent variant (ALAR-style) is the high-risk arm.
- **Method.**
  - SFT from TT5's corpus, rewritten into slots by a deterministic extractor plus a larger model for paraphrase.
  - Optional RL as in ALAR.
- **Experiments.** Structured vs free terse vs latent, on BIRD-fresh and LiveSQLBench.
- **Metrics.** Thought tokens, EX, slot validity rate, verification triggers.
- **Expected result.** Structured slots roughly match terse free text on tokens, with better auditability. Latent may save more tokens but loses inspectability.
- **Risk.** High:
  - it is unclear whether structure helps a 7B model;
  - ALAR [F] and Hybrid Reasoning Agents [S] have already shown latent agent reasoning;
  - the novelty must come from memory-checkable slots.
- **Cost.** **$100–300**.
- **Dependencies.** TT5, X1, RM1.
- **Novelty.**
  - ALAR [F]: −84.6% tokens on tool-use tasks.
  - Hybrid Reasoning Agents [S].
  - Coconut [R].

  Memory-verifiable thought slots were not found.
- **Feeds.** P2.3 (section).

#### SY3. Scheduling and KV management for maintained agent context

- **Hypothesis.**
  - Program-level scheduling of database question streams (Autellix-like) and validity-aware KV eviction (KVFlow-like) improve makespan under 8-way concurrency.
  - Tombstone-append vs rebuild (R2) matters only for long blocks or under API cache-write pricing.
  - Corollary 2c bounds the current gain at ≤ 0.4 s per question.
- **Method.** Scheduler experiments in vLLM, or SGLang for RadixAttention, with LiveSQLBench-Large-like long blocks (84K-token prompts) on a bigger GPU.
- **Experiments.** Makespan and batch-1 vs batch-8 latency for the headline configs; layouts under the evo workload with long blocks.
- **Metrics.** Makespan, p50/p95 latency per question, recomputed prompt tokens.
- **Expected result.** Small at BIRD scale, larger with long contexts. Report the bound honestly.
- **Risk.** Medium: bounded gains, and a serving-stack switch confounds results.
- **Cost.** **$5–10**.
- **Dependencies.** RM1; `serving.md` if it lands.
- **Novelty.**
  - Autellix, KVFlow and Continuum [R] treat cached spans as immutable.
  - PLACEMEM [R] reports no results.
  - Leyline [R] offers splicing without a knowledge-invalidation policy.
- **Feeds.** P2.4 (section).

---

## 4. Dependency graph and ordering

### 4.1 Graph

An arrow A → B means "A unlocks or de-risks B".

```mermaid
flowchart LR
  subgraph Phase0[Phase 0: foundation]
    X3[X3 pre-registration + stats]
    EV1[EV1 fresh-set confirmation + corrected gold]
    RM1[RM1 verified + maintained memory]
    X1[X1 BIRD-train data engine]
    X2[X2 reasoning-model harness]
    OFF[Offline sprint: RM2a, TT1, OP1a, TT3a, RM3a, MA1a]
  end
  subgraph Phase1[Phase 1: cheap GPU, high information]
    TT1[TT1 risk-controlled UGT]
    TT2[TT2 memory-conditioned native thinking]
    EV2[EV2 model generality]
    EV3[EV3 LiveSQLBench + Spider2-Lite]
    RM2[RM2 predicate-level IVM + silent drift]
    TT3[TT3 probes + optimal stopping]
    MA1[MA1 board consistency]
    MA2[MA2 poisoning robustness]
  end
  subgraph Phase2[Phase 2: main contributions]
    OP1[OP1 per-step optimizer]
    TT5[TT5 terse self-distillation]
    RM3[RM3 interpretive certification]
    RM4[RM4 Zipf + answer reuse]
    SY1[SY1 agent-trained spec heads]
    EV5[EV5 API models]
    SY2[SY2 constrained decoding]
    MA3[MA3 cooperative exploration]
  end
  subgraph Phase3[Phase 3: expensive or long]
    TT6[TT6 multi-question RL]
    TT7[TT7 structured/latent thoughts]
    EV4[EV4 ReuseBench]
    RM5[RM5 cross-DB transfer]
    SY3[SY3 scheduling + KV]
  end
  TH1[TH1 theory, continuous]

  X3 --> EV1
  EV1 --> EV2 & EV5 & TT5 & SY1
  RM1 --> RM2 & MA1 & MA2 & TT2 & SY2 & RM4 & RM5 & SY3 & TT5
  X2 --> TT2 & EV2
  X1 --> TT3 & TT5 & OP1 & SY1 & RM5 & TT6
  OFF --> RM2 & TT1 & OP1 & TT3 & RM3 & MA1
  TT1 --> TT2 & OP1 & TT5
  TT3 --> OP1
  EV3 --> RM3 & EV2 & RM2 & EV4
  RM2 --> MA1 & RM4 & EV4 & TT2
  MA1 --> MA3 & EV4
  RM3 --> MA2
  OP1 --> TT6
  TT5 --> TT6 & TT7
  RM4 --> EV4
  RM2 & TT1 & TT3 & MA1 & RM3 --> TH1
```

### 4.2 Ordering and gates

The programme is undated. "Months" are rough effort-ordered windows for a team of 2–3, not commitments.

| Phase | Window | Projects | Gate to leave the phase |
|---|---|---|---|
| 0 | months 0–2 | X3, EV1, RM1, X1, X2, offline sprint; EV3 adapters started (the gold email sent on day 1) | EV1's decision rules evaluated. RM1 evo runs show 0 poisoned joins and 0 invalid facts. X1 corpus ≥ 20k correct trajectories. |
| 1 | months 2–6 | TT1, TT2, EV2, EV3, RM2, TT3, MA1, MA2; **P1.1 submitted** | TT2 says whether native thinking is worth optimizing (T2 go/no-go). RM2's offline replay shows the false-invalidation drop and silent-drift fit (T1 go/no-go). MA1's offline simulation shows whether contention is measurable (T3 go/no-go). |
| 2 | months 6–12 | OP1, TT5, RM3, RM4, SY1, EV5, SY2, MA3; **P1.2, P2.1, P3.1/3.2 drafted** | OP1 beats UGT on the token frontier. TT5 reaches nothink cost at ≥ mem_ngram accuracy (the gate for TT6). |
| 3 | months 12–24 | TT6, TT7, EV4, RM5, SY3; **P1.3, P1.4, P2.2, P2.3, P2.4** | Dissertation assembly. |

**Critical path:** X3 → EV1 → (RM1 ∥ X1) → TT1/TT3 → OP1 → TT5 → TT6.

The T1 line, RM1 → RM2 → RM4/EV4, runs in parallel and is almost GPU-free.

**What to cut first if money tightens:** TT6, TT7, SY1, EV4 (GPU part), EV5's effort sweep. Cutting all of these saves about 80% of the budget, and T1 and the training-free half of T2 survive intact.

---

## 5. The first five things to start immediately

1. **Pre-register and run the fresh-set confirmation (X3 + EV1), and re-score on corrected gold.**
   - **What:** write the hypothesis file before opening v6; run 6 configs × 3 orders on the about 1,028 unused parity-passing dev questions; re-score existing runs on the 211 unchanged held-out questions against `bird_sql_dev_20251106`.
   - **Why first:** every thesis cites the same three numbers (−79% tokens, +13.0 UGT, maintained-memory savings). The weakest of them (UGT) sits on a held-out set reused across three design rounds. This costs $10–20 and removes the single most predictable reviewer objection. It also tells us whether P2.1 can lead with accuracy or must lead with cost.
2. **Unify verified and maintained memory (RM1), including the determinism fix.**
   - **What:** rebase `MaintainedMemory` on `DBMemoryV5`; `ORDER BY` in every defining query; re-run the evo policies × 3 orders.
   - **Why:** T1's central claim ("verify, then maintain") currently rests on two different code versions, and the maintained one is the poisoned one (24 poisoned-join answers in `evo_refresh`). Every T1 and T3 project builds on this store. Code cost is about 1.5 days; GPU about $4–10.
3. **Build the BIRD-train data engine (X1).**
   - **What:** run the frozen reference configs with memory on over the 69 BIRD-train databases with `--record-llm`, k = 4 samples, per-step features and hidden-state extraction at action tokens.
   - **Why:** it unlocks seven projects (TT3, TT5, TT6, TT7, OP1, SY1, RM5). It replaces the 98-question design split, the main overfitting risk for every learned component (learned_stop, UGT, the optimizer), with thousands of questions on databases disjoint from evaluation. It is a one-time $10–25.
4. **Pilot a native thinking model (X2 → TT2 pilot).**
   - **What:** add the reasoning parser and the reasoning/content token split; 30 design questions × {thinking on, thinking off}; then T0–T2 on 200 fresh questions.
   - **Why:** this decides T2's shape. "Thoughts don't buy accuracy" on a 2024 coder model is the most likely reviewer objection, and native reasoning models are where thinking-time reduction matters in 2027. If thinking is worth nothing for SQL agents even on Qwen3, T2 pivots to "never think; train the terse policy" (TT5/TT6). If it is worth a lot, memory-conditioned gating (TT2 T5) becomes P2.1's headline. Cost $3–6.
5. **Run the offline theory-validation sprint (no GPU), and send the LiveSQLBench gold email the same day.**
   - **What:**
     - RM2a: counting and polarity replay of `maintain_log.jsonl`, plus the silent-drift simulation;
     - TT1: CRC/LTT thresholds in `calibrate_ugt.py`;
     - OP1a: per-question oracle and router across the v5 frontier runs;
     - TT3a: Longstaff–Schwartz on `step_dataset.csv.gz`;
     - RM3a: interpretive replay (θ₀ stream, Wilson vs confidence-sequence precision);
     - MA1a: k-staleness simulation and lineage share of stale exposure.
   - **Why:** each item costs days, not dollars, and each is a go/no-go for a GPU project. For example, if OP1a's oracle headroom is under 2 points, OP1 is deprioritized; if RM2a shows no false-invalidation drop, P1.2 must lean on silent drift. The gold email has a human in the loop and the longest latency, so send it now.

---

## 6. Budget roll-up

| Bucket | Projects | Spot $ (low–high) |
|---|---|---|
| Foundation | X1, X2, X3, EV1, RM1 | 25–57 |
| Training-free thinking time and optimization | TT1, TT2, TT3, OP1 | 20–40 |
| Reuse and memory | RM2, RM3, RM4, RM5 | 14–34 |
| Multi-agent | MA1, MA2, MA3 | 7–15 |
| Generality and evaluation | EV2, EV3, EV4, EV5 (API) | 170–415 |
| Trained thinking time | TT5, TT6, TT7 | 540–1,280 |
| Systems | SY1, SY2, SY3 | 68–115 |
| **Total before contingency** | | **≈ $0.85k–1.95k** |
| **With 30% contingency** (failed runs, re-baselining after vLLM upgrades) | | **≈ $1.1k–2.5k** |

On-demand pricing would be about 1.7× the GPU part. TT6 alone is about 45% of the upper bound and is gated behind TT5 and OP1.

**Person-time is the binding constraint, not money:**
- about 90–120 person-weeks across all projects;
- EV4 and TT6 are the largest.

---

## 7. Standing rules for the whole agenda

1. **Pre-register every GPU session** (X3):
   - a dated hypothesis file with a primary family, Holm within the family, and everything else labelled exploratory;
   - decision rules written before results are seen, following `audit_and_roadmap.md` §5.1.
2. **Report the right units:**
   - output tokens first, then LLM s (with batch size) and $ in GPU, API and warehouse views;
   - accuracy as "Δ [cluster CI], n orders", and "no detectable change" unless TOST passes.
3. **Never tune on an evaluation set:**
   - BIRD-train for learning;
   - the design split for calibration;
   - the fresh split and LiveSQLBench for claims;
   - the old held-out set only for continuity with v3–v6.
4. **Verify citations before submission:** every [S] item here must be opened, and the two different "MERIT" papers kept apart, as in `literature_gaps.md`.
5. **Freeze reference configurations after EV1.** New mechanisms are compared against frozen configs on the same code, not across versions.
6. **Keep theory honest:** state each guarantee with its assumptions (announcement completeness, deterministic Q_f, exchangeability), and validate it on data before claiming it (theory §7 lists the current overstatements to fix).

---

## 8. References

**Fetched in this session [F]**
- Hua et al., *SQL-Trail: Multi-Turn Reinforcement Learning with Interleaved Feedback for Text-to-SQL*, arXiv 2601.17699 (Jan 2026). https://arxiv.org/abs/2601.17699
- Peng et al., *BAP-SQL: Budget-Aware Observation Planning for Agentic Text-to-SQL*, arXiv 2608.02876 (Aug 2026). https://arxiv.org/abs/2608.02876
- Patel & Patel, *Reuse, Don't Recompute: Efficient Large Reasoning Model Inference via Memory Orchestration* (ENGRAM-R), arXiv 2511.12987 (v3 Mar 2026). https://arxiv.org/abs/2511.12987
- Jung et al., *Adaptive Latent Agentic Reasoning* (ALAR), arXiv 2606.02871 (Jun 2026). https://arxiv.org/abs/2606.02871
- Sang et al., *CRISP: Compressed Reasoning via Iterative Self-Policy Distillation*, arXiv 2603.05433 (v7 Jul 2026). https://arxiv.org/abs/2603.05433

**Found by search in this session [S]** (open before citing)
- MemForest: Write-Efficient Agent Memory with Decoupled Extraction and Hierarchical View Maintenance, arXiv 2605.23986. https://arxiv.org/pdf/2605.23986
- Jin et al., Pervasive Annotation Errors Break Text-to-SQL Benchmarks and Leaderboards, arXiv 2601.08778 (PVLDB 19; CIDR 2026 version). https://arxiv.org/abs/2601.08778 · https://www.vldb.org/pvldb/vol19/p931-jin.pdf
- MCI-SQL (BIRD-clear revised dev set), arXiv 2603.13390. https://arxiv.org/pdf/2603.13390
- Ruan et al., Doomed from the Start: Early Abort of LLM Agent Episodes via a Recall-Controlled Probe Cascade, arXiv 2607.06503. https://arxiv.org/pdf/2607.06503
- LatentRefusal: Latent-Signal Refusal for Unanswerable Text-to-SQL Queries, arXiv 2601.10398 (ACL Findings 2026). https://arxiv.org/abs/2601.10398
- Abacus: cost-based optimizer for semantic operator systems, arXiv 2505.14661. https://arxiv.org/pdf/2505.14661
- Khan, Verified Detection and Prevention of Concurrency Anomalies in Multi-Agent LLM Systems, arXiv 2606.17182. https://arxiv.org/pdf/2606.17182
- Governed Shared Memory for Multi-Agent LLM Systems, arXiv 2606.24535. https://arxiv.org/pdf/2606.24535
- Shared-memory governance viewpoint, arXiv 2605.04264. https://arxiv.org/pdf/2605.04264
- SDAM: Structure-Difference-Aware Memory Evolution for Complex Text-to-SQL, arXiv 2608.12338. https://arxiv.org/pdf/2608.12338
- SQL-Exchange: Transforming SQL Queries Across Domains, arXiv 2508.07087 (PVLDB 2026). https://arxiv.org/abs/2508.07087
- Hybrid Reasoning Agents, arXiv 2610.18861. https://arxiv.org/pdf/2610.18861
- D-CORE: Incentivizing Task Decomposition in Large Reasoning Models for Complex Tool Use, arXiv 2602.02160. https://arxiv.org/html/2602.02160v1
- Aggarwal & Welleck, L1: Controlling How Long a Reasoning Model Thinks with RL (LCPO), arXiv 2503.04697. https://arxiv.org/abs/2503.04697
- SQL-R1, arXiv 2504.08600 (length reward, via search summary). https://arxiv.org/abs/2504.08600
- Schema-R1, arXiv 2506.11986. https://arxiv.org/pdf/2506.11986
- ReToolSQL: Agentic Reinforcement Learning for Robust Text-to-SQL, arXiv 2608.27796. https://arxiv.org/pdf/2608.27796
- EAGLE 3.1 (vLLM blog, May 2026). https://vllm.ai/blog/2026-05-26-eagle-3-1
- Speculative tool execution for agents, arXiv 2512.15834. https://www.arxiv.org/pdf/2512.15834
- REST: Retrieval-Based Speculative Decoding, arXiv 2311.08252. https://arxiv.org/pdf/2311.08252
- RASD: Retrieval-Augmented Speculative Decoding (evaluated incl. NL2SQL), arXiv 2503.03434. https://arxiv.org/pdf/2503.03434
- XGrammar, arXiv 2411.15100. https://arxiv.org/abs/2411.15100 · XGrammar-2, arXiv 2601.04426. https://arxiv.org/html/2601.04426v2
- Decode-Time Grammars (independent XGrammar overhead measurements), arXiv 2607.18357. https://arxiv.org/pdf/2607.18357
- Scholak et al., PICARD, EMNLP 2021, arXiv 2109.05093. https://arxiv.org/abs/2109.05093
- LLMSigCache (OLAP intent-signature caching), arXiv 2602.19811. https://arxiv.org/abs/2602.19811
- Category-Aware Semantic Caching for Heterogeneous LLM Workloads, arXiv 2510.26835. https://arxiv.org/html/2510.26835v1
- E-valuator (e-processes for agent trajectories), arXiv 2512.03109. https://arxiv.org/html/2512.03109v1
- A-MAC: Adaptive Memory Admission Control for LLM Agents, arXiv 2603.04549. https://arxiv.org/abs/2603.04549
- MemGuard: Persisting Verifier Signals for LLM-Agent Memory Governance, arXiv 2608.21867. https://arxiv.org/pdf/2608.21867
- Gated memory intervention (TAG), arXiv 2604.18206. https://arxiv.org/pdf/2604.18206.pdf · BudgetMem, arXiv 2602.06025. https://www.arxiv.org/pdf/2602.06025
- BIRD train split (9,428 questions; 69 databases per the original paper), arXiv 2305.03111. https://arxiv.org/pdf/2305.03111.pdf

**Verified in the repo docs [R]** (see those files for URLs and tags): Reasoning Contraction (2610.17544), Tether (2610.25123), PACMI (2610.05732), Invalidation Contracts (2609.00243), Planfence (2609.03340), AMV-Guard (2610.31446), Crystallization (2608.07213), Tk-Boost (2602.13521), MEM-SQL (2611.18338), LIMBO (2609.14138), ARES (2603.07915), CogRouter (2602.12662), STEPGATE (2610.07816), Conformal Thinking (2602.03814), Ada-SQL (Findings EMNLP 2026), EllieSQL (2503.22402), CIDR'26 "Supporting Our AI Overlords" (2509.00997), Kaoudi & Giurgiu (2512.11001), Deochake & Mukhopadhyay (2512.22364), Yu et al. (2603.10062), Token Coherence (2603.15183), CoAgent (2606.15376), MINJA (2503.03704), KVFlow (2507.07400), Autellix (2502.13965), Leyline (2606.01065), PLACEMEM (2607.04089), Don't Break the Cache (2601.06007), vCache, Coconut (2412.06769), EnterpriseMem-Bench (2605.26394), STALE (2605.06527), LiveSQLBench, BIRD-Interact (2510.05318), Spider 2.0 (2411.07763), DySQL-Bench, and the classical references in `theory.md` §8 (Blakeley et al.; Gupta, Mumick & Subrahmanian; Levy & Sagiv; DBToaster; provenance semirings; Dar et al.; PBS; leases; Kung & Robinson; CRC; LTT; confidence sequences; betting CS; Longstaff & Schwartz).
