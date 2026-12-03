| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 41.5% |
| Mean / median steps per task | 6.53 / 5.0 |
| Mean prompt tokens per task | 8827 |
| Mean completion tokens per task | 581 |
| Prompt tokens that re-read earlier context | 84.1% |
| Prompt tokens served from prefix cache | 85.9% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 45.3% |
| Exploration steps re-deriving facts from earlier questions | 91.7% |
| ...as share of all steps | 43.5% |
| Repeated identical actions within a question | 469 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 43.1% | 32.1% | 32.4% |
| value_probe | 2.2% | 3.0% | 3.0% |
| partial_query | 12.2% | 15.8% | 15.7% |
| final_draft | 12.1% | 14.9% | 15.0% |
| error_recovery | 16.0% | 18.8% | 18.7% |
| submit | 14.1% | 15.2% | 15.0% |
| format_error | 0.4% | 0.2% | 0.2% |
