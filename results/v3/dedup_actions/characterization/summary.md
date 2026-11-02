| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.0% |
| Mean / median steps per task | 6.40 / 5.0 |
| Mean prompt tokens per task | 8864 |
| Mean completion tokens per task | 562 |
| Prompt tokens that re-read earlier context | 83.5% |
| Prompt tokens served from prefix cache | 85.3% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 45.8% |
| Exploration steps re-deriving facts from earlier questions | 91.7% |
| ...as share of all steps | 43.5% |
| Repeated identical actions within a question | 385 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 43.7% | 33.1% | 33.3% |
| value_probe | 2.1% | 2.1% | 2.2% |
| partial_query | 13.0% | 17.2% | 17.1% |
| final_draft | 12.2% | 15.7% | 15.7% |
| error_recovery | 13.7% | 15.7% | 15.6% |
| submit | 14.9% | 15.8% | 15.7% |
| format_error | 0.4% | 0.3% | 0.3% |
