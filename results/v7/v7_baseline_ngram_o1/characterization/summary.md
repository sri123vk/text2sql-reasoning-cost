| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 44.2% |
| Mean / median steps per task | 6.49 / 5.0 |
| Mean prompt tokens per task | 8112 |
| Mean completion tokens per task | 572 |
| Prompt tokens that re-read earlier context | 84.3% |
| Prompt tokens served from prefix cache | 86.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 42.9% |
| Exploration steps re-deriving facts from earlier questions | 92.0% |
| ...as share of all steps | 41.0% |
| Repeated identical actions within a question | 456 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 40.5% | 29.8% | 40.7% |
| value_probe | 2.4% | 2.7% | 2.0% |
| partial_query | 12.0% | 15.9% | 16.7% |
| final_draft | 13.4% | 16.5% | 16.4% |
| error_recovery | 17.3% | 20.2% | 11.9% |
| submit | 14.4% | 14.8% | 12.2% |
| format_error | 0.0% | 0.0% | 0.0% |
