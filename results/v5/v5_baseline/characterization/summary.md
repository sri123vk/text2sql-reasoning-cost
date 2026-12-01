| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 42.0% |
| Mean / median steps per task | 6.65 / 5.0 |
| Mean prompt tokens per task | 9248 |
| Mean completion tokens per task | 597 |
| Prompt tokens that re-read earlier context | 84.8% |
| Prompt tokens served from prefix cache | 86.5% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 42.9% |
| Exploration steps re-deriving facts from earlier questions | 91.4% |
| ...as share of all steps | 41.5% |
| Repeated identical actions within a question | 510 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.0% | 30.5% | 30.7% |
| value_probe | 1.9% | 2.0% | 2.0% |
| partial_query | 13.2% | 17.1% | 17.2% |
| final_draft | 11.8% | 14.6% | 14.6% |
| error_recovery | 18.1% | 20.8% | 20.5% |
| submit | 14.0% | 15.1% | 15.0% |
| format_error | 0.0% | 0.0% | 0.0% |
