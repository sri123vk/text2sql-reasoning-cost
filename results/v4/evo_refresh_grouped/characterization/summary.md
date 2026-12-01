| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 31.4% |
| Mean / median steps per task | 4.75 / 4.0 |
| Mean prompt tokens per task | 8229 |
| Mean completion tokens per task | 536 |
| Prompt tokens that re-read earlier context | 83.6% |
| Prompt tokens served from prefix cache | 90.1% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 30.8% |
| Exploration steps re-deriving facts from earlier questions | 83.4% |
| ...as share of all steps | 24.6% |
| Repeated identical actions within a question | 355 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 28.2% | 19.9% | 20.1% |
| value_probe | 2.5% | 2.1% | 2.2% |
| partial_query | 15.1% | 16.8% | 16.9% |
| final_draft | 16.7% | 17.6% | 17.6% |
| error_recovery | 17.3% | 22.8% | 23.0% |
| submit | 19.4% | 16.1% | 16.1% |
| format_error | 0.7% | 4.7% | 4.2% |
