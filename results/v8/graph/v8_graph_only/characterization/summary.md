| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.5% |
| Mean / median steps per task | 5.76 / 5.0 |
| Mean prompt tokens per task | 8824 |
| Mean completion tokens per task | 610 |
| Prompt tokens that re-read earlier context | 84.0% |
| Prompt tokens served from prefix cache | 87.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 42.3% |
| Exploration steps re-deriving facts from earlier questions | 90.3% |
| ...as share of all steps | 37.8% |
| Repeated identical actions within a question | 363 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 39.7% | 32.2% | 32.4% |
| value_probe | 2.6% | 2.0% | 2.1% |
| partial_query | 11.4% | 14.2% | 14.2% |
| final_draft | 15.7% | 18.6% | 18.4% |
| error_recovery | 13.7% | 15.7% | 15.6% |
| submit | 16.5% | 14.4% | 14.4% |
| format_error | 0.4% | 2.8% | 2.9% |
