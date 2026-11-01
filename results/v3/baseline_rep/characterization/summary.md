| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 42.0% |
| Mean / median steps per task | 6.86 / 5.0 |
| Mean prompt tokens per task | 10028 |
| Mean completion tokens per task | 602 |
| Prompt tokens that re-read earlier context | 84.9% |
| Prompt tokens served from prefix cache | 86.5% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 43.6% |
| Exploration steps re-deriving facts from earlier questions | 92.6% |
| ...as share of all steps | 42.0% |
| Repeated identical actions within a question | 586 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.3% | 30.9% | 31.1% |
| value_probe | 2.3% | 2.3% | 2.4% |
| partial_query | 12.6% | 16.9% | 16.8% |
| final_draft | 11.4% | 14.1% | 14.2% |
| error_recovery | 16.9% | 20.0% | 19.7% |
| submit | 15.2% | 15.4% | 15.3% |
| format_error | 0.3% | 0.4% | 0.4% |
