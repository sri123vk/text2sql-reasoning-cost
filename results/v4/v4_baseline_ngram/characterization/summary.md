| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.2% |
| Mean / median steps per task | 6.53 / 5.0 |
| Mean prompt tokens per task | 9215 |
| Mean completion tokens per task | 572 |
| Prompt tokens that re-read earlier context | 84.0% |
| Prompt tokens served from prefix cache | 85.7% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 44.7% |
| Exploration steps re-deriving facts from earlier questions | 92.3% |
| ...as share of all steps | 43.3% |
| Repeated identical actions within a question | 447 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 43.0% | 32.4% | 41.4% |
| value_probe | 1.7% | 1.7% | 1.9% |
| partial_query | 12.8% | 17.2% | 17.5% |
| final_draft | 13.0% | 15.9% | 16.1% |
| error_recovery | 14.6% | 16.8% | 10.7% |
| submit | 14.8% | 16.0% | 12.4% |
| format_error | 0.0% | 0.0% | 0.0% |
