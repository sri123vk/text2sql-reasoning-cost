| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.5% |
| Mean / median steps per task | 5.13 / 5.0 |
| Mean prompt tokens per task | 7554 |
| Mean completion tokens per task | 463 |
| Prompt tokens that re-read earlier context | 80.4% |
| Prompt tokens served from prefix cache | 82.7% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 41.2% |
| Exploration steps re-deriving facts from earlier questions | 90.0% |
| ...as share of all steps | 36.8% |
| Repeated identical actions within a question | 209 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 39.1% | 30.0% | 30.3% |
| value_probe | 2.1% | 2.0% | 2.1% |
| partial_query | 13.2% | 15.9% | 15.9% |
| final_draft | 16.5% | 19.9% | 19.8% |
| error_recovery | 10.6% | 13.6% | 13.5% |
| submit | 18.6% | 18.6% | 18.5% |
| format_error | 0.0% | 0.0% | 0.0% |
