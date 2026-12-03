| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 42.8% |
| Mean / median steps per task | 6.33 / 5.0 |
| Mean prompt tokens per task | 7525 |
| Mean completion tokens per task | 563 |
| Prompt tokens that re-read earlier context | 83.4% |
| Prompt tokens served from prefix cache | 85.5% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 44.1% |
| Exploration steps re-deriving facts from earlier questions | 92.4% |
| ...as share of all steps | 41.7% |
| Repeated identical actions within a question | 366 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.9% | 30.8% | 41.0% |
| value_probe | 2.2% | 2.2% | 2.1% |
| partial_query | 11.7% | 15.1% | 16.4% |
| final_draft | 13.0% | 17.8% | 17.2% |
| error_recovery | 15.9% | 18.6% | 10.5% |
| submit | 15.3% | 15.6% | 12.8% |
| format_error | 0.0% | 0.0% | 0.0% |
