# Cost-aware controller (ideas 3 + 6): offline results

**Code:**
- `rr/controller.py`: the `controller` mechanism.
- `scripts/train_controller.py`: dataset, training and offline evaluation.
- `tests/test_controller.py`: tests.
- `docs/design/controller.md`: design.

**How it decides.** At each step, two stages:
1. **Stop or continue.** It maximizes P(correct) − λ·(LLM $ + warehouse $ at data scale S + verification $) − μ·staleness risk.
2. **If continuing, which plan.** The options are:
   - think, then act;
   - act without a thought;
   - prefer metadata (describe) over exploratory SQL;
   - verify a join;
   - retrieve memory again.

The model is trained on design questions only.

> **Protocol note.** During development, held-out numbers were printed for two rejected variants. Each fix had a design-split reason, but the held-out set was not used only once. **Treat the held-out numbers below as indicative.**

## Data and models

- **Data:** 51 non-evolving runs (v3/v4/v5), 78,085 decision points (19,610 design, 58,475 held-out).
- **Costs:**
  - LLM: 59.8 ms per decode token.
  - Warehouse: the per-run cost matches the warehouse model exactly at 1× and 1000×.
- **Held-out AUC:**

  | Model | AUC |
  |---|---|
  | P(fallback correct) | 0.79 |
  | P(fix) | 0.78 |
  | P(break) | 0.74 |
  | Per-arm SQL, with thought / without | 0.76 / 0.71 |
  | Per-arm metadata, with thought / without | 0.63 / 0.60 |

- **λ was chosen on design,** with a budget of at most 1.0 point accuracy loss:
  - 42.17 per $ at 1×;
  - 0.562 per $ at 1000× data.

## 1. Stop / commit (exact held-out replay, 50 runs, 15,000 run-questions)

Share of total $ saved within a given accuracy budget:

| Scale | Budget | Controller | learned_stop | Hindsight oracle |
|---|---|---|---|---|
| 1× | −0.5 pts | 9.5% | 7.9% | 27.7% |
| 1× | −1 pt | 13.5% | 13.1% | 27.7% |
| 1× | −2 pts | 21.6% | 21.4% | 27.7% |
| 1000× | −0.5 pts | 23.0% | 7.3% | 29.8% |
| 1000× | −1 pt | 26.7% | 15.7% | 29.8% |
| 1000× | −2 pts | 32.0% | 25.6% | 29.8% |

**At the design-chosen λ:**

| Scale | Controller | learned_stop |
|---|---|---|
| 1× | −0.71 pts, 12.0% saved | −0.24 pts, 7.9% saved |
| 1000× | −0.36 pts, 16.6% saved | −0.24 pts, 7.3% saved |

**What this shows:**
- **At 1×** the two policies are about equal.
- **At 1000×,** warehouse cost is more than 95% of the bill. There, stopping where the predicted remaining scan is large roughly doubles the savings.

## 2. Choosing the plan at each step: cannot be evaluated offline

**Off-policy estimates disagree** (logged 0.310; direct model 0.455; SNIPS 0.360; doubly robust 0.436).

**The policy picks "metadata without a thought" about 70% of the time, against 5% in the logs.** The doubly-robust gain of +0.13 is not credible:
- for 85% of the policy's choices, the logging probability is below 0.05;
- the effective sample size is about 850 of 51k rows;
- on the uncertainty-gated thinking runs alone, SNIPS and doubly robust disagree in sign;
- the full sequence of choices matches 0.2% of trajectories.

The cause: which action was taken is confounded with the run's condition. **Live GPU runs are required.**

## 3. Headroom

A per-question oracle choosing among three configurations would reach 67.3%, against 55.3% for uncertainty-gated thinking alone, at about the thinking-free agent's cost.

**But run-to-run variance explains much of that headroom.** Three runs of a single configuration already reach about 67% "any-correct" (see `results/analysis/offline_checks/REPORT.md`).

## Not tested offline

- Staleness and maintenance costs: zero on static databases.
- Verify and retrieve: they use hand-set rules, because no logged run contains them.

## GPU plan

`chtc/runs_v8_controller.txt`:
- **Phase A (design split):** go on only if the controller is within 2 points of uncertainty-gated thinking and its chosen actions are not degenerate.
- **Phase B (held-out):**
  - confirmatory: stop-only controller;
  - exploratory: the full controller.
