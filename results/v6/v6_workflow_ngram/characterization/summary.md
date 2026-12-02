| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 42.0% |
| Mean / median steps per task | 5.54 / 5.0 |
| Mean prompt tokens per task | 8836 |
| Mean completion tokens per task | 432 |
| Prompt tokens that re-read earlier context | 80.2% |
| Prompt tokens served from prefix cache | 88.6% |
| LLM share of (LLM + DB) time | 98.3% |
| Exploration share of steps (schema + value probes) | 47.2% |
| Exploration steps re-deriving facts from earlier questions | 91.8% |
| ...as share of all steps | 45.0% |
| Repeated identical actions within a question | 163 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 45.9% | 36.5% | 41.4% |
| value_probe | 1.3% | 1.3% | 1.1% |
| partial_query | 11.0% | 14.6% | 15.0% |
| final_draft | 14.6% | 19.2% | 19.7% |
| error_recovery | 10.7% | 11.7% | 9.3% |
| submit | 16.5% | 16.8% | 13.6% |
| format_error | 0.0% | 0.0% | 0.0% |
