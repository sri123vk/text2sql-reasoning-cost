| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.0% |
| Mean / median steps per task | 3.30 / 3.0 |
| Mean prompt tokens per task | 8395 |
| Mean completion tokens per task | 244 |
| Prompt tokens that re-read earlier context | 62.2% |
| Prompt tokens served from prefix cache | 94.6% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 18.4% |
| Exploration steps re-deriving facts from earlier questions | 73.2% |
| ...as share of all steps | 15.4% |
| Repeated identical actions within a question | 95 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 16.8% | 7.1% | 9.3% |
| value_probe | 1.7% | 1.6% | 2.0% |
| partial_query | 17.8% | 19.9% | 23.0% |
| final_draft | 24.1% | 29.5% | 35.0% |
| error_recovery | 11.2% | 12.1% | 9.5% |
| submit | 28.4% | 29.8% | 21.2% |
| format_error | 0.0% | 0.0% | 0.0% |
