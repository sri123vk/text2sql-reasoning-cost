# Cost-aware per-step controller: a query optimizer over reasoning (Ideas 3 + 6)

Code: `rr/controller.py` (mechanism `controller`). Training and offline evaluation:
`scripts/train_controller.py` → `results/analysis/controller/`. Tests: `tests/test_controller.py`.
Run list: `chtc/runs_v8_controller.txt`. Related: `rr/learned_stop.py`, `rr/submit_mechs.py` (UGT),
`scripts/analysis/warehouse/` (cost model), `docs/research/theory.md` (R3, R5),
`docs/research/master_agenda.md` (T2, OP1).

Status: trained offline on the design split; evaluated offline on held-out once. Nothing has run on
a GPU yet.

## 1. Framing: each step is a physical-plan choice

A database query optimizer has three parts: a plan space, a cost model, and cardinality and
selectivity estimates. Its job is to pick the cheapest plan that answers the query. The controller
does the same for the agent's *next step*.

| Query optimizer | Controller |
|---|---|
| plan space (scan, index, join order) | arms: think, act without thought, explore metadata, exploratory SQL, verify, retrieve, commit, stop |
| cardinality estimate | predicted remaining decode tokens and warehouse bytes (Poisson heads) |
| selectivity / correctness of a rewrite | P(fallback correct), P(continuing turns wrong→right / right→wrong) per arm (logistic heads) |
| cost model ($, I/O) | C_LLM + C_SQL(S) + C_verification + C_maintenance, in dollars |
| objective | maximize E[acc] − λ·E[cost] − μ·E[staleness risk] |
| statistics refresh | retraining on new traces (X1 corpus) |

**What is new relative to `learned_stop`:**
- the cost is **two-sided**: the LLM *and* the warehouse, at a data-scale parameter S;
- the action set is wider than stop/continue;
- the logged runs are treated as a **contextual bandit** with a natural mixture logging policy.

## 2. Objective and cost model

At decision point t (after step t), with context x and arm a:

  Q(x, a) = P(correct | x, a) − λ·[C_LLM(x, a) + C_SQL(x, a; S) + C_ver(x, a)] − μ·risk(x, a)

- **P(correct | x, stop)** = fb(x), the probability that the fallback (the last `run_sql` without
  error) is correct.
- **P(correct | x, a)** for a continuation arm = clip(fb + up_a(x) − down(x)). The *gain* is modeled
  directly, as in `learned_stop`. Two separately estimated absolute probabilities make a noisy
  comparison: in a first version that did this, no λ on the grid met a 0.25-point accuracy budget on
  design.
- **C_LLM** = predicted remaining decode tokens × ms/token × $/LLM-second.
  - ms/token is fitted on the design traces.
  - $/LLM-second is the median, over runs, of the warehouse report's GPU-view LLM $ divided by LLM
    seconds, so the LLM side matches `results/analysis/warehouse/`.
- **C_SQL(S)** uses the BigQuery on-demand model of `scripts/analysis/warehouse/model.py`.
  - Billed logical bytes × S × $6.25/TiB, with a 10 MiB-per-table minimum; metadata is free; the
    per-question result cache applies.
  - The minimum makes the cost non-linear in S. So two heads are trained, for 1x and 1000x, and
    C_SQL(S) = max(ŵ₁, ŵ₁₀₀₀·S/1000): the minimum dominates at small S, scanned bytes at large S.
- **C_ver**: the verify probe's billed bytes (join-key columns) × S.
- **C_maintenance**: the amortized per-question refresh cost of maintained memory.
  - It is constant across arms, so it does not change decisions. It is logged for total-cost accounting.
- **risk**: `stale_rate` when the prompt holds memory schema lines and the arm acts on memory without
  re-reading the database (stop, `*_fast`); otherwise 0. It defaults to 0 (static databases).
- **λ** is in $⁻¹: 1/λ is what one correct answer is worth.

## 3. Arms and how the harness realizes them (existing hooks only)

| Arm | Realization | Hook |
|---|---|---|
| `stop` → **commit** | if the last step is the fallback and returned rows: a synthesized `submit` of that query (0 LLM tokens; the result cache makes the re-execution free); status `submitted` | `wrap_llm` |
| `stop` → **stop** | otherwise: `state['stop']`, then the agent's fallback (as `learned_stop` / `loop_stop`) | `observe_step` |
| `sql_think` | an unchanged turn (the model chooses; usually `run_sql`) | none |
| `sql_fast` | act without thought: the turn is pre-filled with `Action:` | `prefill` |
| `explore_think` | one-turn note on the latest observation: prefer `describe_table` over exploratory SQL (bytes are billed) | `transform_messages` |
| `explore_fast` | the same note plus the `Action:` prefill | both |
| **verify** (modifier on commit) | one `COUNT(c) − COUNT(DISTINCT c)` probe per side of every join key of the fallback; a many-to-many join cancels the commit and adds a one-line fan-out note | `observe_step` + `transform_messages` |
| **retrieve** (modifier) | after an unknown-table or unknown-column error, the schema/memory lines (from the prompt) for the tables the failing query touches are re-surfaced under the observation | `transform_messages` |

**Two-stage decision** (`ControllerModel.decide`):
1. **Stop or continue.** Q(stop) is compared with the *pooled* continuation value: continuing under
   the logging policy, with pooled up, tok and wh heads.
   - The comparison is not against the max over the four per-arm values. That max is biased upward
     (winner's curse): a version that used it almost never stopped.
   - Stage 1 is exactly the quantity a trajectory replay can evaluate.
2. **Which plan.** If continuing, take the plan arm with the largest per-arm Q.

**Modifier gates.** These are priors, not learned values, because the logs contain no such actions:
- verify runs iff `verify_gain · (1 − fb) > λ · C_ver`;
- retrieve runs iff `retrieve_gain > λ · (added prompt cost)`.

**Logging.** Each step records `step['controller_info']`:
- `arm`, `realized`, `applied` (the plan the previous decision set);
- per entry: q, p, predicted tokens, c_llm and c_sql;
- the verify and retrieve details.

So an online run can be re-analysed offline with the same decision quantities.

## 4. Context features (online-available only; identical offline and online)

**`rr.learned_stop.step_features` (49 features):**
- action counts, errors and streaks, repeats;
- fallback shape;
- tokens and latency;
- UGT probe p and mode;
- gate p.

**Added (`rr.controller.ctx_features`):**
- `log_ctx0`: first-step prompt size, a proxy for the memory block;
- `log_db_mb`: database logical size;
- `log_last_sql_mb`, `log_fb_mb`, `log_mean_sql_mb`: billed bytes of queries so far, through regex
  binding against the catalog (no sqlglot at run time);
- `frac_thought`, `last_thought`: run style;
- `last_err_unknown`.

**Not used:**
- **Memory coverage** in the strict sense: which tables of the eventual query are in memory. The saved
  traces do not store the prefix memory block, so `log_ctx0` stands in for it.
- **Data scale.** It enters through the cost heads, not the features.

## 5. Offline learning and evaluation (`scripts/train_controller.py`)

**Dataset.**
- One row per decision point of the 51 non-evolving runs (78,085 rows).
- The logged arm is the plan of step t+1:
  - a submit of the fallback counts as `stop`;
  - otherwise metadata vs SQL × with vs without a Thought.
- Outcomes:
  - final correctness;
  - remaining decode tokens;
  - remaining warehouse $ at 1x and 1000x, priced per query; this reproduces `per_run.csv` exactly;
  - the exact stop-now label (execution cache of `learned_stop`).

**Training.**
- Design split only, with 5-fold CV grouped by question.
- Out-of-fold Platt calibration.
- λ per scale chosen on the design out-of-fold replay, as the most $ saved within 1.0 point of no
  stopping.
- The propensity model π0(arm | x) is multinomial and also fitted on design.

**Evaluation (held-out, once):**
1. **Exact replay** of the stop/commit stage on each run's realized trajectories. It is compared with
   `learned_stop` (both swept), the base runs (baseline, no_thoughts, nothink_mem, mem, UGT, combo)
   and the no-loss hindsight oracle, on accuracy vs total $ at S = 1 and 1000.
2. **One-step off-policy evaluation** of the full arm choice: DM, SNIPS and doubly robust, with
   cluster-bootstrap CIs. Also reported:
   - overlap: the propensity of the chosen arm and the effective sample size;
   - a UGT-runs-only subset, the only condition that mixes think and fast within a run;
   - sequential support: the share of trajectories where the controller agrees with every logged arm.
3. **Question-level routing oracle** over the three v5 memory configurations (full information),
   as headroom.

**Findings** (`results/analysis/controller/`; offline, on the saved cluster traces):
- **The stop/commit stage is validated offline.**
  - At 1x it matches `learned_stop`, because LLM cost dominates.
  - At 1000x, where the warehouse is 95%+ of total $, the two-sided cost roughly doubles the savings
    at matched accuracy. Pooled over held-out runs: 23.0% vs 7.3% of total $ within −0.5 points, and
    26.7% vs 15.7% within −1 point. The no-loss hindsight oracle is 29.8%.
- **The plan-choice stage is *not identified* offline.**
  - The learned policy prefers `explore_fast`, about 70% of decisions vs 5% in the logs.
  - For 85% of its choices the logging propensity is below 0.05, so DR reduces to the direct-method
    term. That term is confounded by run condition.
  - SNIPS and DR disagree in sign on the UGT subset.
  - The controller agrees with every logged arm on only 0.2% of trajectories.
  - Online runs are required.
- **There is headroom for plan choice.** The per-question oracle over the v5 memory configurations
  reaches 67.3% vs 55.3% for the best single plan (UGT), at about nothink cost. That is far above the
  OP1a kill criterion of 2 points.

## 6. Relation to theory (`docs/research/theory.md`)

- **R5 (optimal stopping).** Stage 1 is τ_L with a two-sided cost. Theorem 5a (never later than
  optimal, given exact probabilities) applies unchanged, because the continuation is still "run to the
  end". Proposition 5c applies too: sweeping λ traces only the lower convex hull. The Longstaff–Schwartz
  continuation-value fit remains the principled upgrade.
- **R3 (risk control).** A deployable λ should come from Learn-then-Test on a held-out probe run: the
  largest λ (most savings) whose accuracy drop vs the reference is ≤ ε with probability ≥ 1 − δ. The
  feedback-covariate-shift caveat applies even more strongly to plan-choice arms than to UGT. The
  design choice of λ here is a point estimate.

## 7. Registration (not applied; `rr/mechanisms.py` and `scripts/run_agent.py` were not edited)

`rr/mechanisms.py`, in `build_mechanisms`, before the final `else`:

```python
        elif n == "controller":
            from .controller import build as build_controller
            mechs.append(build_controller(args))
```

`scripts/run_agent.py`, in `parse_args`:

```python
    p.add_argument("--controller-model", default="results/analysis/controller/model.json")
    p.add_argument("--controller-lambda", type=float, default=None,
                   help="controller: $^-1 (1/lambda = $ per correct answer); default: the model's per-scale value")
    p.add_argument("--controller-mu", type=float, default=0.0, help="controller: weight of staleness risk")
    p.add_argument("--controller-scale", type=float, default=1.0, help="controller: warehouse data-scale factor S")
    p.add_argument("--controller-stale-rate", type=float, default=0.0)
    p.add_argument("--controller-catalog-dir", default="results/analysis/warehouse/cache")
    p.add_argument("--controller-arms", default=None, help="comma list, e.g. stop,sql_think (stop-only)")
    p.add_argument("--controller-no-retrieve", action="store_true")
    p.add_argument("--controller-no-verify", action="store_true")
    p.add_argument("--controller-maintenance-usd", type=float, default=0.0)
```

**Placement in a mechanism list:**
- **Stop-only on top of UGT:** put `controller` *first* (outermost `wrap_llm`), so a commit
  short-circuits the UGT probe.
- **Full arm set:** replace `ugt` and `submit_gate`, because two thinking gates would both pre-fill.

## 8. GPU validation plan (`chtc/runs_v8_controller.txt`)

**Phase A (design, 98 questions):**
- `ugt` vs `ugt` + stop-only controller at 1000x;
- the full controller at 1x and at 1000x.

Promote to phase B only if A's accuracy is within 2 points of UGT and the arm mix is not degenerate.

**Phase B (held-out, 300 questions):**
- **References:** UGT, nothink_mem, baseline, UGT+learned_stop.
- **Confirmatory:** UGT + stop-only controller at S ∈ {1, 1000} and λ ∈ {0.18, 0.562 (rec.), 1.78} at
  1000x, plus baseline + stop-only controller at 1000x.
- **Exploratory:** the full controller at S ∈ {1, 1000}, and a version without the retrieve/verify
  modifiers.

**Analysis of the online runs:**
- the Pareto of accuracy vs total $ (re-priced with the warehouse model);
- the arm mix from `controller_info`;
- calibration of the predicted costs: `controller_info` predictions vs realized cost.

## 9. Known limits

- **Offline cost uses tokens × a constant ms/token**, not batch-dependent latency.
- **Warehouse bytes** have no partition pruning or clustering; S scales every column uniformly.
- **The warehouse cost heads are only slightly better than a constant.** Future bytes are hard to
  predict from the trajectory so far. At large S the decision leans on them, so better
  "cardinality" estimates (e.g. EXPLAIN-based) are the natural next step.
- **Staleness and maintenance terms are inactive offline** (static databases). The verify and
  retrieve gates use priors.
- **λ chosen on 98 design questions** is a point estimate. Use Learn-then-Test (R3) before claiming
  a guarantee.
