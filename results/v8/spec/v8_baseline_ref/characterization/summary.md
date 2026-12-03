| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 45.0% |
| Mean / median steps per task | 6.56 / 5.0 |
| Mean prompt tokens per task | 9279 |
| Mean completion tokens per task | 574 |
| Prompt tokens that re-read earlier context | 84.3% |
| Prompt tokens served from prefix cache | 86.0% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 44.8% |
| Exploration steps re-deriving facts from earlier questions | 91.8% |
| ...as share of all steps | 43.9% |
| Repeated identical actions within a question | 502 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 43.2% | 32.6% | 32.8% |
| value_probe | 1.6% | 1.7% | 1.8% |
| partial_query | 12.8% | 16.7% | 16.7% |
| final_draft | 12.9% | 16.5% | 16.6% |
| error_recovery | 14.8% | 16.7% | 16.4% |
| submit | 14.6% | 15.7% | 15.7% |
| format_error | 0.0% | 0.0% | 0.0% |
