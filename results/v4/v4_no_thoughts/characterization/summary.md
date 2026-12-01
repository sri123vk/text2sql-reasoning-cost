| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 45.5% |
| Mean / median steps per task | 6.41 / 5.0 |
| Mean prompt tokens per task | 7196 |
| Mean completion tokens per task | 161 |
| Prompt tokens that re-read earlier context | 80.8% |
| Prompt tokens served from prefix cache | 83.1% |
| LLM share of (LLM + DB) time | 64.0% |
| Exploration share of steps (schema + value probes) | 45.4% |
| Exploration steps re-deriving facts from earlier questions | 92.8% |
| ...as share of all steps | 46.8% |
| Repeated identical actions within a question | 419 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 43.6% | 14.1% | 14.8% |
| value_probe | 1.8% | 2.1% | 1.8% |
| partial_query | 13.1% | 21.0% | 23.1% |
| final_draft | 12.5% | 21.7% | 20.8% |
| error_recovery | 13.7% | 15.1% | 16.8% |
| submit | 15.3% | 26.0% | 22.6% |
| format_error | 0.0% | 0.0% | 0.0% |
