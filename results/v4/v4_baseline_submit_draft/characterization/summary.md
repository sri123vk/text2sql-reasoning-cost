| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 43.5% |
| Mean / median steps per task | 6.58 / 5.0 |
| Mean prompt tokens per task | 10920 |
| Mean completion tokens per task | 577 |
| Prompt tokens that re-read earlier context | 71.1% |
| Prompt tokens served from prefix cache | 74.9% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 44.8% |
| Exploration steps re-deriving facts from earlier questions | 90.7% |
| ...as share of all steps | 42.0% |
| Repeated identical actions within a question | 497 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.6% | 31.9% | 33.0% |
| value_probe | 2.1% | 2.4% | 2.6% |
| partial_query | 11.7% | 15.3% | 15.8% |
| final_draft | 12.8% | 16.3% | 17.1% |
| error_recovery | 16.8% | 19.6% | 19.8% |
| submit | 13.9% | 14.6% | 11.6% |
| format_error | 0.0% | 0.0% | 0.0% |
