| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 54.5% |
| Mean / median steps per task | 3.33 / 3.0 |
| Mean prompt tokens per task | 8577 |
| Mean completion tokens per task | 243 |
| Prompt tokens that re-read earlier context | 63.2% |
| Prompt tokens served from prefix cache | 94.4% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 19.2% |
| Exploration steps re-deriving facts from earlier questions | 69.7% |
| ...as share of all steps | 14.9% |
| Repeated identical actions within a question | 87 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.7% | 7.2% | 9.9% |
| value_probe | 1.4% | 1.4% | 1.5% |
| partial_query | 18.2% | 20.5% | 23.4% |
| final_draft | 23.9% | 29.5% | 35.2% |
| error_recovery | 10.0% | 11.1% | 8.5% |
| submit | 28.8% | 30.4% | 21.5% |
| format_error | 0.0% | 0.0% | 0.0% |
