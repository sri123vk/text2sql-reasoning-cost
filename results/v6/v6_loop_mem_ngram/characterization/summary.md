| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.5% |
| Mean / median steps per task | 3.68 / 3.0 |
| Mean prompt tokens per task | 4493 |
| Mean completion tokens per task | 382 |
| Prompt tokens that re-read earlier context | 75.7% |
| Prompt tokens served from prefix cache | 88.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 25.3% |
| Exploration steps re-deriving facts from earlier questions | 78.6% |
| ...as share of all steps | 19.5% |
| Repeated identical actions within a question | 79 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 23.8% | 18.5% | 22.0% |
| value_probe | 1.4% | 1.4% | 1.6% |
| partial_query | 16.8% | 19.9% | 21.3% |
| final_draft | 21.6% | 25.0% | 28.6% |
| error_recovery | 11.3% | 13.0% | 9.7% |
| submit | 25.1% | 22.2% | 16.8% |
| format_error | 0.0% | 0.0% | 0.0% |
