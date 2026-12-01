| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 29.1% |
| Mean / median steps per task | 5.88 / 5.0 |
| Mean prompt tokens per task | 9451 |
| Mean completion tokens per task | 578 |
| Prompt tokens that re-read earlier context | 84.7% |
| Prompt tokens served from prefix cache | 87.8% |
| LLM share of (LLM + DB) time | 97.5% |
| Exploration share of steps (schema + value probes) | 36.1% |
| Exploration steps re-deriving facts from earlier questions | 86.7% |
| ...as share of all steps | 31.7% |
| Repeated identical actions within a question | 476 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 33.9% | 25.2% | 25.2% |
| value_probe | 2.2% | 2.0% | 2.0% |
| partial_query | 14.7% | 18.0% | 17.9% |
| final_draft | 13.7% | 17.5% | 17.6% |
| error_recovery | 20.3% | 23.7% | 23.6% |
| submit | 15.1% | 13.6% | 13.6% |
| format_error | 0.0% | 0.0% | 0.0% |
