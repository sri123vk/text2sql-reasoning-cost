| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 44.5% |
| Mean / median steps per task | 6.36 / 5.0 |
| Mean prompt tokens per task | 7692 |
| Mean completion tokens per task | 555 |
| Prompt tokens that re-read earlier context | 83.5% |
| Prompt tokens served from prefix cache | 85.6% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 44.4% |
| Exploration steps re-deriving facts from earlier questions | 92.0% |
| ...as share of all steps | 42.7% |
| Repeated identical actions within a question | 390 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.4% | 31.8% | 32.0% |
| value_probe | 2.0% | 2.0% | 2.0% |
| partial_query | 12.2% | 16.5% | 16.5% |
| final_draft | 13.0% | 16.4% | 16.5% |
| error_recovery | 15.5% | 17.5% | 17.3% |
| submit | 14.9% | 15.8% | 15.7% |
| format_error | 0.0% | 0.0% | 0.0% |
