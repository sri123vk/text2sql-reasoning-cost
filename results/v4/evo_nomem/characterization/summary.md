| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 27.4% |
| Mean / median steps per task | 6.98 / 6.0 |
| Mean prompt tokens per task | 9940 |
| Mean completion tokens per task | 656 |
| Prompt tokens that re-read earlier context | 85.5% |
| Prompt tokens served from prefix cache | 87.1% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 44.6% |
| Exploration steps re-deriving facts from earlier questions | 91.2% |
| ...as share of all steps | 41.2% |
| Repeated identical actions within a question | 507 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.2% | 28.9% | 29.1% |
| value_probe | 2.4% | 2.2% | 2.1% |
| partial_query | 14.3% | 18.0% | 17.9% |
| final_draft | 11.2% | 14.1% | 14.2% |
| error_recovery | 15.8% | 20.1% | 19.9% |
| submit | 13.7% | 12.9% | 12.9% |
| format_error | 0.5% | 3.8% | 3.8% |
