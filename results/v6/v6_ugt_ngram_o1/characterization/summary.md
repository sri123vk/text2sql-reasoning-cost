| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 51.0% |
| Mean / median steps per task | 3.35 / 3.0 |
| Mean prompt tokens per task | 8917 |
| Mean completion tokens per task | 244 |
| Prompt tokens that re-read earlier context | 62.1% |
| Prompt tokens served from prefix cache | 94.7% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 18.8% |
| Exploration steps re-deriving facts from earlier questions | 74.3% |
| ...as share of all steps | 16.3% |
| Repeated identical actions within a question | 94 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 16.7% | 6.6% | 9.1% |
| value_probe | 2.0% | 1.7% | 2.2% |
| partial_query | 16.7% | 19.1% | 22.2% |
| final_draft | 24.9% | 30.7% | 36.3% |
| error_recovery | 12.3% | 13.1% | 9.9% |
| submit | 27.3% | 28.7% | 20.3% |
| format_error | 0.0% | 0.0% | 0.0% |
