# Learned stopping policy (offline)

Code: `rr/learned_stop.py` (mechanism `learned_stop`), `scripts/train_stop_policy.py`, `tests/test_learned_stop.py`. Model: `model.json`.

## Rule

After each step, stop when `value × (p_up − p_down) < expected remaining LLM seconds`.

- **p_up:** the probability that continuing turns a wrong fallback answer into a right one.
- **p_down:** the probability that continuing turns a right fallback answer into a wrong one.
- **Fallback answer:** the last query that ran without error. The policy never stops before one exists.

All 49 features are available online.

## Data and labels

- **Runs:** 51 saved runs (v3, v4, v5). The evolving-database runs are excluded because their database changed during the run.
- **Decision points:** 78,085 in total: 19,610 on design questions and 58,475 on held-out questions.
- **Labels:** exact, obtained by executing every distinct fallback query (9,417 pairs). This reproduces the stored correctness for 99.97% of final answers.
- **Training data:** the design split only, with 5-fold cross-validation grouped by question. `value` was also chosen on design. The held-out split was used once, for the final evaluation.

## Models

| Model | AUC | Log loss |
|---|---|---|
| p_up, logistic regression (calibrated) | 0.766 | 0.4365 |
| p_down, logistic regression (calibrated) | 0.875 | 0.0240 |
| p_up, gradient boosting (reference only) | 0.777 | 0.4348 |

A Poisson model predicts the remaining LLM seconds (error 13.2 s, vs 17.3 s for a constant).

The chosen value is 631 s. It is the setting that saves the most time on design while staying at most 0.25 points of accuracy below LoopStop.

## Held-out results (50 runs × 300 questions; replay on realized trajectories)

| Policy | LLM s saved | Δ accuracy (exact) | Lost / gained |
|---|---|---|---|
| LoopStop (heuristic) | 10.0% | −0.02 | 3 / 0 |
| Learned, alone | 8.5% | −0.24 | 58 / 22 |
| **Learned + LoopStop** | **14.8%** | **−0.24** | 58 / 22 |
| Learned + LoopStop, value 2512 | 11.9% | −0.03 | 22 / 17 |
| Learned + LoopStop, value 251 | 21.7% | −1.06 | 221 / 62 |
| Best possible (stop only where nothing is lost) | 28.5% | +0.77 | 0 / 115 |

**What this shows:**

1. **Alone, the learned policy does not beat LoopStop.** At equal accuracy loss it saves 5.0%, against LoopStop's 10.0%.
2. **Added to LoopStop, it saves more.** It mostly stops at points where LoopStop does not, so the two add up: +4.8 points of savings at −0.2 points of accuracy.
3. **There is a lot of headroom:** the best possible stopping saves 28.5%. What limits the policy is how well it ranks p_up (AUC 0.78), not the stopping rule itself.

## Caveats

- **Replay vs. live runs.** Replay stops a question at the chosen step, so its outcome matches what a live run would produce up to that point. But the remaining-cost estimate uses the latency the later steps actually had.
- **Simple comparison.** The rule only compares stopping now with never stopping; it never considers stopping at a later step.
- **Proposed GPU check:** `v6_combo_learnedstop_ngram, short_thoughts+loop_stop+db_memory_prefix+learned_stop, 1, yes, ngram`, compared against `v5_combo_ngram`.
