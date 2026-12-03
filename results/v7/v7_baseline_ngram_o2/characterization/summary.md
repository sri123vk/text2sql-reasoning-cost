| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 43.0% |
| Mean / median steps per task | 6.26 / 5.0 |
| Mean prompt tokens per task | 7425 |
| Mean completion tokens per task | 545 |
| Prompt tokens that re-read earlier context | 83.1% |
| Prompt tokens served from prefix cache | 85.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 44.2% |
| Exploration steps re-deriving facts from earlier questions | 92.4% |
| ...as share of all steps | 42.7% |
| Repeated identical actions within a question | 341 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.6% | 31.9% | 41.7% |
| value_probe | 1.6% | 1.6% | 1.6% |
| partial_query | 12.1% | 15.7% | 16.3% |
| final_draft | 12.2% | 15.2% | 16.1% |
| error_recovery | 16.1% | 19.4% | 11.3% |
| submit | 15.5% | 16.2% | 13.0% |
| format_error | 0.0% | 0.0% | 0.0% |
