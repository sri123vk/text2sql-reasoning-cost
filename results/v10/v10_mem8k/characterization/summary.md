| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 51.3% |
| Mean / median steps per task | 4.41 / 4.0 |
| Mean prompt tokens per task | 7133 |
| Mean completion tokens per task | 122 |
| Prompt tokens that re-read earlier context | 74.3% |
| Prompt tokens served from prefix cache | 88.4% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 38.6% |
| Exploration steps re-deriving facts from earlier questions | 87.9% |
| ...as share of all steps | 36.9% |
| Repeated identical actions within a question | 95 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 37.0% | 9.8% | 15.2% |
| value_probe | 1.6% | 1.6% | 2.1% |
| partial_query | 13.1% | 19.0% | 20.8% |
| final_draft | 19.1% | 29.2% | 38.9% |
| error_recovery | 7.7% | 7.3% | 4.4% |
| submit | 21.4% | 33.0% | 18.7% |
| format_error | 0.0% | 0.0% | 0.0% |
