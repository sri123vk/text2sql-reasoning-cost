| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.0% |
| Mean / median steps per task | 6.74 / 5.0 |
| Mean prompt tokens per task | 9636 |
| Mean completion tokens per task | 591 |
| Prompt tokens that re-read earlier context | 84.6% |
| Prompt tokens served from prefix cache | 0.0% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 44.5% |
| Exploration steps re-deriving facts from earlier questions | 90.6% |
| ...as share of all steps | 41.7% |
| Repeated identical actions within a question | 575 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.7% | 31.8% | 31.4% |
| value_probe | 2.9% | 2.9% | 3.2% |
| partial_query | 12.2% | 16.1% | 15.6% |
| final_draft | 12.6% | 15.8% | 16.0% |
| error_recovery | 17.0% | 18.6% | 19.0% |
| submit | 13.6% | 14.7% | 14.8% |
| format_error | 0.0% | 0.1% | 0.1% |
