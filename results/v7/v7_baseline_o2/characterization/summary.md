| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 44.2% |
| Mean / median steps per task | 6.34 / 5.0 |
| Mean prompt tokens per task | 7461 |
| Mean completion tokens per task | 552 |
| Prompt tokens that re-read earlier context | 83.4% |
| Prompt tokens served from prefix cache | 85.6% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 43.7% |
| Exploration steps re-deriving facts from earlier questions | 92.4% |
| ...as share of all steps | 42.1% |
| Repeated identical actions within a question | 345 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.7% | 31.2% | 31.3% |
| value_probe | 1.9% | 2.1% | 2.1% |
| partial_query | 12.2% | 16.2% | 16.2% |
| final_draft | 13.2% | 16.2% | 16.2% |
| error_recovery | 15.7% | 18.2% | 18.1% |
| submit | 15.3% | 16.1% | 16.1% |
| format_error | 0.0% | 0.0% | 0.0% |
