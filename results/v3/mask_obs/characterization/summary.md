| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 43.5% |
| Mean / median steps per task | 6.69 / 5.0 |
| Mean prompt tokens per task | 7494 |
| Mean completion tokens per task | 594 |
| Prompt tokens that re-read earlier context | 83.6% |
| Prompt tokens served from prefix cache | 74.6% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 44.3% |
| Exploration steps re-deriving facts from earlier questions | 92.1% |
| ...as share of all steps | 42.3% |
| Repeated identical actions within a question | 528 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.9% | 31.5% | 31.7% |
| value_probe | 2.3% | 2.4% | 2.4% |
| partial_query | 12.6% | 15.7% | 15.8% |
| final_draft | 13.4% | 16.9% | 17.1% |
| error_recovery | 16.1% | 19.3% | 19.0% |
| submit | 13.1% | 13.6% | 13.6% |
| format_error | 0.5% | 0.5% | 0.5% |
