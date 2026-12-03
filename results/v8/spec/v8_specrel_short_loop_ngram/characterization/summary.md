| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 43.2% |
| Mean / median steps per task | 3.49 / 3.0 |
| Mean prompt tokens per task | 5573 |
| Mean completion tokens per task | 209 |
| Prompt tokens that re-read earlier context | 69.9% |
| Prompt tokens served from prefix cache | 73.7% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 20.6% |
| Exploration steps re-deriving facts from earlier questions | 69.6% |
| ...as share of all steps | 14.7% |
| Repeated identical actions within a question | 143 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 18.2% | 8.7% | 9.9% |
| value_probe | 2.4% | 2.0% | 2.7% |
| partial_query | 18.9% | 21.7% | 26.6% |
| final_draft | 21.0% | 25.5% | 29.8% |
| error_recovery | 15.3% | 16.9% | 12.6% |
| submit | 24.2% | 25.2% | 18.4% |
| format_error | 0.0% | 0.0% | 0.0% |
