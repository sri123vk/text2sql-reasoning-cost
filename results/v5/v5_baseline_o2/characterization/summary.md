| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 43.2% |
| Mean / median steps per task | 6.65 / 5.0 |
| Mean prompt tokens per task | 9369 |
| Mean completion tokens per task | 579 |
| Prompt tokens that re-read earlier context | 84.4% |
| Prompt tokens served from prefix cache | 86.1% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 44.3% |
| Exploration steps re-deriving facts from earlier questions | 91.4% |
| ...as share of all steps | 42.7% |
| Repeated identical actions within a question | 519 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.2% | 32.0% | 32.2% |
| value_probe | 2.2% | 2.3% | 2.4% |
| partial_query | 13.1% | 17.1% | 17.1% |
| final_draft | 12.0% | 14.7% | 14.7% |
| error_recovery | 16.1% | 18.4% | 18.2% |
| submit | 14.0% | 15.1% | 15.0% |
| format_error | 0.5% | 0.4% | 0.4% |
