| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 37.7% |
| Mean / median steps per task | 3.45 / 3.0 |
| Mean prompt tokens per task | 14595 |
| Mean completion tokens per task | 406 |
| Prompt tokens that re-read earlier context | 60.0% |
| Prompt tokens served from prefix cache | 96.7% |
| LLM share of (LLM + DB) time | 100.0% |
| Exploration share of steps (schema + value probes) | 17.5% |
| Exploration steps re-deriving facts from earlier questions | 75.2% |
| ...as share of all steps | 16.3% |
| Repeated identical actions within a question | 330 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 16.4% | 16.3% | 16.1% |
| value_probe | 1.1% | 0.8% | 0.8% |
| partial_query | 17.5% | 19.8% | 19.9% |
| final_draft | 16.1% | 11.1% | 11.5% |
| error_recovery | 29.5% | 40.3% | 39.5% |
| submit | 19.1% | 11.6% | 12.0% |
| format_error | 0.4% | 0.1% | 0.1% |
