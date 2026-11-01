| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 45.0% |
| Mean / median steps per task | 6.70 / 5.0 |
| Mean prompt tokens per task | 8412 |
| Mean completion tokens per task | 407 |
| Prompt tokens that re-read earlier context | 83.2% |
| Prompt tokens served from prefix cache | 85.5% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 44.4% |
| Exploration steps re-deriving facts from earlier questions | 93.0% |
| ...as share of all steps | 42.7% |
| Repeated identical actions within a question | 476 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.2% | 27.9% | 28.3% |
| value_probe | 3.2% | 3.4% | 3.4% |
| partial_query | 12.3% | 17.3% | 17.2% |
| final_draft | 12.3% | 17.0% | 17.0% |
| error_recovery | 15.4% | 17.7% | 17.6% |
| submit | 15.5% | 16.6% | 16.5% |
| format_error | 0.0% | 0.0% | 0.0% |
