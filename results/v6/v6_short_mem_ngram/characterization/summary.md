| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 47.0% |
| Mean / median steps per task | 4.44 / 3.0 |
| Mean prompt tokens per task | 6976 |
| Mean completion tokens per task | 358 |
| Prompt tokens that re-read earlier context | 80.9% |
| Prompt tokens served from prefix cache | 89.4% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 25.6% |
| Exploration steps re-deriving facts from earlier questions | 82.6% |
| ...as share of all steps | 21.1% |
| Repeated identical actions within a question | 337 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 23.0% | 14.5% | 20.0% |
| value_probe | 2.5% | 2.2% | 2.4% |
| partial_query | 14.8% | 17.1% | 19.5% |
| final_draft | 24.3% | 29.2% | 31.4% |
| error_recovery | 14.1% | 16.6% | 10.2% |
| submit | 21.3% | 20.3% | 16.5% |
| format_error | 0.0% | 0.0% | 0.0% |
