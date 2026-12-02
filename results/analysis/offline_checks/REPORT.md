# Offline validation of the theory notes: determinism, dependency keys, risk control, routing headroom and staleness

*2026-12-01, branch `maintained-memory`.* No GPU and no new LLM calls. Every number comes from `results/v4` and `results/v5`, replayed against the dev DuckDB files.

**To reproduce,** run these from `scripts/analysis/offline_checks/`, in order (about 15 minutes on a laptop):

1. `determinism.py`
2. `dep_key_replay.py`
3. `ugt_crc.py`
4. `oracle_router.py`
5. `staleness_sim.py` (needs the output of `dep_key_replay.py`)

`determinism.py` and `dep_key_replay.py` take `--db-dir` (default `../bird_duckdb/duckdb`).

## 1. Determinism of defining queries

Each defining query was run 3 times on one connection and 3 times on fresh connections, at DuckDB threads 1, 2 and 4.

| Fact kind | Defining query | Items | Items with more than one text |
|---|---|---|---|
| values, v4 refresh | DISTINCT … LIMIT 13 | 20 columns | **2** (1 at threads = 2) |
| values, current code | … ORDER BY c | 20 | 0 |
| v5 rich-schema examples | SELECT * LIMIT 20 | 75 tables | 0 |
| v5 rich-schema examples, with ORDER BY rowid | | 75 | 0 |
| key-join and join-existence checks | | 136 joins | 0 |
| catalog | | 11 databases | 0 |

**The two nondeterministic columns** are both in tables larger than one DuckDB row group (122,880 rows):
- `card_games.legalities.format` (427,907 rows, 15 distinct values) returned two different sets. LIMIT 13 keeps whichever 13 values arrive first.
- `european_football_2.Player_Attributes.attacking_work_rate` (183,978 rows) returned the same list in two orders.

**Stored values facts against a v4 refresh on unchanged data:**
- 13 of 14 stored values facts differ from the v4 refresh text, and 14 of 14 from the ordered text, because the agent wrote them in its own format and order.
- 6 of the 14 hold the same complete set of values.

**In the v4 evolving-database runs,** all 29 refresh events were necessary column renames; none was spurious.

**Caveat:** the repeat counts are small, so these are lower bounds on nondeterminism.

## 2. Finer dependency keys

**Method.**
- For each run, the memory store was rebuilt by feeding the recorded steps through MaintainedMemory with the v4 query, and the 96 changes were applied to DuckDB copies.
- The rebuild is exact: it matches the recorded log on all 96 changes, and the memory block on all 398 questions, in each of the three runs.
- At every change, each stored fact was judged twice, before and after: validity in the `evo_safety.py` sense, and the exact output of the ordered query.

**evo_refresh** (1,176 fact–change pairs, 49 of which needed an update):

| Rule | Flagged | Unnecessary | Missed |
|---|---|---|---|
| table | 342 | 293 (85.7%) | 0 |
| column (deployed) | 244 | 195 (79.9%) | 0 |
| polarity | 244 | 195 | 0 |
| fine | 50 | 1 | 0 |

How the deployed column rule's 244 flags break down:

| Change kind | Flagged → necessary |
|---|---|
| Renames | 169 → 49 (the fine rule flags exactly these 49) |
| Deletes | 75 → 0 (the fine rule flags 1) |
| Recodes | 0 → 0 |

| Fact kind | Flagged → necessary |
|---|---|
| tables | 30 → 0 |
| failure | 49 → 1 |
| join | 136 → 19 |
| schema | 29 → 29 |
| values | 0 → 0 |

**evo_invalidate:** column keys drop 181 facts, 137 of them unnecessarily (75.7%). The fine rule flags 44, exactly the necessary ones.

**evo_stale:** the fine rule flags 77, of which 29 are unnecessary. Those 29 facts were already invalid, and the delta rule flags them conservatively.

**Caveats:**
- There is one change stream, and it has no inserts.
- Validity is checked at claim level only (a join returns a row, listed values exist), not semantic correctness.
- The rename rule relies on the old and new names being announced.

## 3. UGT risk control

**Data:** v5_ugt_probe, design split, 98 questions, 331 probes.

**Methods:**
- LTT (Learn-then-Test) tests thresholds from τ = 0.995 downward at δ = 0.05.
- CRC (conformal risk control) bound = n/(n+1) · mean loss + 1/(n+1).

| Action | Gated / disagree at τ = 0.85 | CP95 upper (selective) | LTT τ̂ at α = .02 / .05 / .10 | CRC τ̂ at α = .02 / .05 / .10 | CRC bound at deployed τ |
|---|---|---|---|---|---|
| list_tables | 7 / 0 | 0.348 | 1.01 / 1.01 / 1.01 | 0.70 / 0.55 / 0.50 | 0.0101 |
| describe_table | 31 / 1 | 0.144 | 1.01 / 1.01 / 1.01 | 0.85 / 0.70 / 0.60 | 0.0121 |
| run_sql | 28 / 1 | 0.159 | 1.01 / 1.01 / 1.01 | 0.65 / 0.50 / 0.50 | 0.0118 |
| submit (never gated) | 0 / 0 | – | 1.01 / 1.01 / 1.01 | 0.995 / 0.95 / 0.55 | 0.0101 |
| pooled non-submit | 66 / 2 | 0.092 | 1.01 / 1.01 / 1.01 | 0.85 / 0.80 / 0.65 | 0.0138 |

A threshold of 1.01 means "never gate".

**Findings:**
- **Marginal guarantee:** CRC certifies the deployed τ = 0.85 at α = 0.02 for every action.
- **The loss denominator must be fixed in advance.** Normalizing by the question's probes of that action gives these thresholds at α = 0.05, matching theory R3:

  | Action | τ̂ |
  |---|---|
  | run_sql | 0.55 |
  | describe_table | 0.80 |
  | list_tables | 0.60 |
  | submit | 0.99 |

- **No selective certificate on 98 questions.**
  - Fixed-sequence LTT stops at its first grid point (τ = 0.995), which has no gated non-submit probe.
  - Skipping empty grid points, or Bonferroni over the grid, certifies nothing either.
  - A single pre-registered test at τ = 0.85 certifies pooled non-submit selective risk ≤ 0.10 (p = 0.033), but not ≤ 0.05 (p = 0.35).
- **Sample size needed** for α = 0.05, δ = 0.05:

  | Scope | Gated probes needed |
  |---|---|
  | pooled | 260 |
  | describe_table | 336 |
  | run_sql | 530 |

  α = 0.02 is unattainable, because the observed disagreement rate (about 3%) is higher than that.
- **Submit:** at τ = 0.995, 53 probes are gated, with 4 disagreements (7.5%).

**Caveats:**
- The guarantee is agreement with the always-think policy, not correctness.
- It ignores the shift caused by the gate's own decisions, and the clustering into 11 databases.
- The design split was already used to choose τ.

## 4. Per-question oracle (held-out, n = 300)

| Configuration | Accuracy | Output tokens/q | LLM s/q | API $/1k q |
|---|---|---|---|---|
| nothink_mem_ngram | 50.0% | 122 | 6.30 | 1.918 |
| ugt_ngram | 55.3% | 239 | 11.50 | 2.205 |
| mem_ngram | 51.0% | 200 | 10.07 | 1.648 |
| combo_ngram | 50.0% | 296 | 13.23 | 2.112 |
| baseline | 42.3% | 584 | 37.94 | 4.401 |
| oracle | 72.3% | 134 | 7.16 | 1.354 |

- **Coverage:** 83 questions are solved by no configuration and 73 by all five.
- **Solved by exactly one configuration:**

  | Configuration | Questions |
  |---|---|
  | nothink | 11 |
  | ugt | 8 |
  | combo | 7 |
  | baseline | 6 |
  | mem | 3 |

- **Over all 398 questions:** oracle 69.8% vs best single configuration 54.5%.
- **Noise floor:** running one configuration in several question orders and counting a question as solved if any run gets it right already gives:

  | Configuration | Runs | Mean single run | Any-correct |
  |---|---|---|---|
  | baseline | 3 | 43.6% | 49.7% |
  | combo | 2 | 50.0% | 59.7% |
  | ugt_echo | 3 | 44.6% | 67.3% |

- **Routers learned on design:**

  | Router | Accuracy | Output tokens/q |
  |---|---|---|
  | per difficulty | 54.3% | 198 |
  | per database | 50.3% | – |
  | per database and difficulty | 53.7% | – |

**Conclusion:**
- The nominal +17 points of the oracle is mostly run-to-run variance.
- A per-step optimizer (OP1) has to be tested against an equal number of runs.
- The cost side of the oracle is more robust: the cheapest correct run is usually the no-thought one.

## 5. k-bounded staleness (evo_stale replay)

**Per-change chance that a fact becomes false, by fact kind:**

| Fact kind | Hazard |
|---|---|
| schema | 0.056 |
| join | 0.041 |
| failure | 0.007 |
| tables | 0 |
| values | 0 |

| k | Stale reads/q | Questions exposed | Revalidations/q | DB ms/q | Prop. 4a predicted | Stale reads in lineage |
|---|---|---|---|---|---|---|
| 0 | 0 | 0% | 2.87 | 11.5 | 0 | – |
| 1 | 0.206 | 16.6% | 1.31 | 5.2 | 0.229 | 49% |
| 2 | 0.513 | 33.2% | 0.80 | 3.2 | 0.436 | 45% |
| 4 | 0.910 | 56.5% | 0.39 | 1.6 | 0.814 | 44% |
| 8 | 1.472 | 74.1% | 0.14 | 0.5 | 1.403 | 43% |
| ∞ | 1.643 | 75.6% | 0 | 0 | 1.662 | 42% |

**Results:**
- At k = ∞ it matches the `fact_truth_cache` figure exactly (1.643 stale facts per question, 75.6% of questions exposed).
- Proposition 4a's prediction is within 15% of the simulation at every k.
- Proposition 4b: k = 0 is optimal.
- Theorem 4c: checking facts at commit time would miss more than half of stale reads, because those only steer the agent and never appear in the submitted SQL.

**Caveats:**
- A refreshed fact is assumed to be made false by the same later changes as its old text.
- Lineage is a name match on the submitted SQL, not true provenance.
- The simulation is off-policy.

## Not done

The learned-stop continuation value (R5, TT3a).
