| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 47.5% |
| Mean / median steps per task | 3.25 / 3.0 |
| Mean prompt tokens per task | 13328 |
| Mean completion tokens per task | 191 |
| Prompt tokens that re-read earlier context | 61.8% |
| Prompt tokens served from prefix cache | 89.9% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 18.4% |
| Exploration steps re-deriving facts from earlier questions | 62.7% |
| ...as share of all steps | 11.4% |
| Repeated identical actions within a question | 81 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 16.1% | 5.8% | 6.8% |
| value_probe | 2.3% | 2.2% | 2.7% |
| partial_query | 15.9% | 17.2% | 21.4% |
| final_draft | 25.1% | 29.0% | 36.5% |
| error_recovery | 11.5% | 12.9% | 9.0% |
| submit | 29.1% | 33.0% | 23.6% |
| format_error | 0.0% | 0.0% | 0.0% |
