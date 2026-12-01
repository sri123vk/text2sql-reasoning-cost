| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 36.9% |
| Mean / median steps per task | 3.29 / 3.0 |
| Mean prompt tokens per task | 13516 |
| Mean completion tokens per task | 399 |
| Prompt tokens that re-read earlier context | 58.2% |
| Prompt tokens served from prefix cache | 96.9% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 14.5% |
| Exploration steps re-deriving facts from earlier questions | 67.3% |
| ...as share of all steps | 11.0% |
| Repeated identical actions within a question | 319 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 13.2% | 12.2% | 12.3% |
| value_probe | 1.3% | 0.9% | 1.1% |
| partial_query | 17.7% | 20.7% | 25.1% |
| final_draft | 16.5% | 12.0% | 16.4% |
| error_recovery | 31.7% | 42.5% | 32.5% |
| submit | 19.5% | 11.6% | 12.6% |
| format_error | 0.2% | 0.0% | 0.0% |
