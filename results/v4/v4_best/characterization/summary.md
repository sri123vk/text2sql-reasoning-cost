| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 50.0% |
| Mean / median steps per task | 3.18 / 2.0 |
| Mean prompt tokens per task | 3588 |
| Mean completion tokens per task | 186 |
| Prompt tokens that re-read earlier context | 66.8% |
| Prompt tokens served from prefix cache | 88.9% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 16.8% |
| Exploration steps re-deriving facts from earlier questions | 67.5% |
| ...as share of all steps | 12.8% |
| Repeated identical actions within a question | 52 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 14.8% | 11.6% | 11.7% |
| value_probe | 2.1% | 2.3% | 2.3% |
| partial_query | 15.0% | 22.7% | 22.5% |
| final_draft | 26.4% | 41.7% | 41.1% |
| error_recovery | 11.6% | 16.2% | 16.0% |
| submit | 30.2% | 5.5% | 6.4% |
| format_error | 0.0% | 0.0% | 0.0% |
