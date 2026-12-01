| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.2% |
| Mean / median steps per task | 6.53 / 5.0 |
| Mean prompt tokens per task | 8944 |
| Mean completion tokens per task | 809 |
| Prompt tokens that re-read earlier context | 85.0% |
| Prompt tokens served from prefix cache | 86.1% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 45.6% |
| Exploration steps re-deriving facts from earlier questions | 92.0% |
| ...as share of all steps | 44.9% |
| Repeated identical actions within a question | 458 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 43.5% | 23.3% | 32.6% |
| value_probe | 2.0% | 1.5% | 2.1% |
| partial_query | 14.5% | 13.9% | 19.3% |
| final_draft | 13.7% | 11.6% | 16.2% |
| error_recovery | 11.5% | 34.9% | 13.9% |
| submit | 14.7% | 14.9% | 15.9% |
| format_error | 0.0% | 0.0% | 0.0% |
