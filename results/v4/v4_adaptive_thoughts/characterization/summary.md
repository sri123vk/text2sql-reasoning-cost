| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.2% |
| Mean / median steps per task | 6.73 / 6.0 |
| Mean prompt tokens per task | 7976 |
| Mean completion tokens per task | 322 |
| Prompt tokens that re-read earlier context | 82.5% |
| Prompt tokens served from prefix cache | 84.5% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 46.7% |
| Exploration steps re-deriving facts from earlier questions | 93.0% |
| ...as share of all steps | 44.3% |
| Repeated identical actions within a question | 343 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 43.8% | 25.5% | 26.3% |
| value_probe | 2.9% | 2.0% | 2.1% |
| partial_query | 14.1% | 16.8% | 16.9% |
| final_draft | 12.3% | 15.2% | 15.1% |
| error_recovery | 12.2% | 19.7% | 19.2% |
| submit | 14.6% | 20.8% | 20.4% |
| format_error | 0.0% | 0.0% | 0.0% |
