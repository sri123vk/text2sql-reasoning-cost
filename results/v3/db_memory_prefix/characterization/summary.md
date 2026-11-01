| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.5% |
| Mean / median steps per task | 4.29 / 3.0 |
| Mean prompt tokens per task | 6427 |
| Mean completion tokens per task | 468 |
| Prompt tokens that re-read earlier context | 81.7% |
| Prompt tokens served from prefix cache | 90.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 23.4% |
| Exploration steps re-deriving facts from earlier questions | 82.1% |
| ...as share of all steps | 20.1% |
| Repeated identical actions within a question | 311 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 22.2% | 16.2% | 16.3% |
| value_probe | 1.2% | 1.2% | 1.3% |
| partial_query | 16.3% | 17.8% | 17.7% |
| final_draft | 19.7% | 22.1% | 22.1% |
| error_recovery | 18.7% | 23.8% | 23.9% |
| submit | 21.8% | 18.8% | 18.7% |
| format_error | 0.1% | 0.1% | 0.1% |
