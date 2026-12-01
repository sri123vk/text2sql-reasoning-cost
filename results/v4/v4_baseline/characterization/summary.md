| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 43.5% |
| Mean / median steps per task | 6.66 / 5.0 |
| Mean prompt tokens per task | 9305 |
| Mean completion tokens per task | 589 |
| Prompt tokens that re-read earlier context | 84.5% |
| Prompt tokens served from prefix cache | 86.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 44.0% |
| Exploration steps re-deriving facts from earlier questions | 90.7% |
| ...as share of all steps | 42.7% |
| Repeated identical actions within a question | 521 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.2% | 31.4% | 31.6% |
| value_probe | 1.8% | 1.9% | 1.9% |
| partial_query | 13.1% | 17.3% | 17.3% |
| final_draft | 12.0% | 14.9% | 15.0% |
| error_recovery | 17.7% | 20.9% | 20.8% |
| submit | 13.2% | 13.6% | 13.5% |
| format_error | 0.0% | 0.0% | 0.0% |
