| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 45.0% |
| Mean / median steps per task | 6.74 / 5.0 |
| Mean prompt tokens per task | 8529 |
| Mean completion tokens per task | 416 |
| Prompt tokens that re-read earlier context | 83.4% |
| Prompt tokens served from prefix cache | 85.6% |
| LLM share of (LLM + DB) time | 99.3% |
| Exploration share of steps (schema + value probes) | 42.5% |
| Exploration steps re-deriving facts from earlier questions | 92.2% |
| ...as share of all steps | 41.9% |
| Repeated identical actions within a question | 505 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 40.3% | 27.2% | 36.2% |
| value_probe | 2.2% | 2.3% | 2.1% |
| partial_query | 13.3% | 18.6% | 18.5% |
| final_draft | 13.2% | 18.1% | 18.3% |
| error_recovery | 14.8% | 17.1% | 11.8% |
| submit | 16.2% | 16.8% | 13.1% |
| format_error | 0.0% | 0.0% | 0.0% |
