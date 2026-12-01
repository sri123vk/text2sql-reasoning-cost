| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 41.5% |
| Mean / median steps per task | 6.49 / 5.0 |
| Mean prompt tokens per task | 9061 |
| Mean completion tokens per task | 566 |
| Prompt tokens that re-read earlier context | 83.9% |
| Prompt tokens served from prefix cache | 85.7% |
| LLM share of (LLM + DB) time | 99.4% |
| Exploration share of steps (schema + value probes) | 43.2% |
| Exploration steps re-deriving facts from earlier questions | 91.7% |
| ...as share of all steps | 42.9% |
| Repeated identical actions within a question | 498 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.0% | 32.2% | 32.4% |
| value_probe | 1.2% | 1.4% | 1.4% |
| partial_query | 13.5% | 17.0% | 16.9% |
| final_draft | 13.2% | 16.8% | 16.9% |
| error_recovery | 15.5% | 16.7% | 16.6% |
| submit | 14.6% | 15.9% | 15.8% |
| format_error | 0.0% | 0.0% | 0.0% |
