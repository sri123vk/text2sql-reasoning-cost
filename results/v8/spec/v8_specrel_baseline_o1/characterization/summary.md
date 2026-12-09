| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.5% |
| Mean / median steps per task | 4.52 / 3.0 |
| Mean prompt tokens per task | 8954 |
| Mean completion tokens per task | 379 |
| Prompt tokens that re-read earlier context | 80.7% |
| Prompt tokens served from prefix cache | 82.7% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 13.3% |
| Exploration steps re-deriving facts from earlier questions | 63.0% |
| ...as share of all steps | 9.0% |
| Repeated identical actions within a question | 555 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 11.3% | 5.5% | 5.8% |
| value_probe | 2.0% | 1.4% | 1.5% |
| partial_query | 16.7% | 18.0% | 18.4% |
| final_draft | 20.1% | 20.1% | 20.1% |
| error_recovery | 29.6% | 36.8% | 36.3% |
| submit | 20.3% | 18.1% | 18.0% |
| format_error | 0.0% | 0.0% | 0.0% |
