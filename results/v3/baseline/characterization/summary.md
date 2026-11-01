| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 43.2% |
| Mean / median steps per task | 6.78 / 5.0 |
| Mean prompt tokens per task | 9494 |
| Mean completion tokens per task | 610 |
| Prompt tokens that re-read earlier context | 85.1% |
| Prompt tokens served from prefix cache | 86.8% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 42.3% |
| Exploration steps re-deriving facts from earlier questions | 91.5% |
| ...as share of all steps | 41.0% |
| Repeated identical actions within a question | 543 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.1% | 30.2% | 30.4% |
| value_probe | 1.2% | 1.3% | 1.3% |
| partial_query | 13.4% | 16.9% | 16.9% |
| final_draft | 11.9% | 14.4% | 14.5% |
| error_recovery | 17.7% | 21.6% | 21.3% |
| submit | 14.2% | 15.3% | 15.2% |
| format_error | 0.4% | 0.4% | 0.3% |
