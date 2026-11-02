| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 41.2% |
| Mean / median steps per task | 6.43 / 5.0 |
| Mean prompt tokens per task | 8987 |
| Mean completion tokens per task | 577 |
| Prompt tokens that re-read earlier context | 83.9% |
| Prompt tokens served from prefix cache | 85.7% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 44.2% |
| Exploration steps re-deriving facts from earlier questions | 91.8% |
| ...as share of all steps | 40.6% |
| Repeated identical actions within a question | 434 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.0% | 31.2% | 31.4% |
| value_probe | 2.2% | 2.3% | 2.4% |
| partial_query | 12.0% | 15.3% | 15.3% |
| final_draft | 11.1% | 13.4% | 13.4% |
| error_recovery | 17.8% | 22.8% | 22.6% |
| submit | 13.9% | 14.3% | 14.3% |
| format_error | 0.9% | 0.6% | 0.6% |
