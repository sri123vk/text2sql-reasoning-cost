| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 28.1% |
| Mean / median steps per task | 6.96 / 6.0 |
| Mean prompt tokens per task | 9724 |
| Mean completion tokens per task | 634 |
| Prompt tokens that re-read earlier context | 85.5% |
| Prompt tokens served from prefix cache | 87.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 45.8% |
| Exploration steps re-deriving facts from earlier questions | 91.1% |
| ...as share of all steps | 42.2% |
| Repeated identical actions within a question | 572 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.1% | 29.7% | 29.9% |
| value_probe | 3.6% | 5.2% | 5.2% |
| partial_query | 13.1% | 16.8% | 16.7% |
| final_draft | 12.0% | 14.7% | 14.7% |
| error_recovery | 15.6% | 17.0% | 17.0% |
| submit | 13.1% | 13.0% | 12.9% |
| format_error | 0.4% | 3.7% | 3.7% |
