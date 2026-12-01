| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 45.2% |
| Mean / median steps per task | 6.53 / 5.0 |
| Mean prompt tokens per task | 8949 |
| Mean completion tokens per task | 578 |
| Prompt tokens that re-read earlier context | 84.3% |
| Prompt tokens served from prefix cache | 86.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 43.7% |
| Exploration steps re-deriving facts from earlier questions | 91.5% |
| ...as share of all steps | 42.5% |
| Repeated identical actions within a question | 481 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.1% | 31.7% | 32.0% |
| value_probe | 1.7% | 1.7% | 1.8% |
| partial_query | 12.5% | 16.6% | 16.6% |
| final_draft | 12.0% | 14.9% | 15.0% |
| error_recovery | 17.9% | 20.9% | 20.6% |
| submit | 13.7% | 14.1% | 14.0% |
| format_error | 0.0% | 0.1% | 0.1% |
