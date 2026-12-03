| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.0% |
| Mean / median steps per task | 4.38 / 4.0 |
| Mean prompt tokens per task | 7256 |
| Mean completion tokens per task | 90 |
| Prompt tokens that re-read earlier context | 69.3% |
| Prompt tokens served from prefix cache | 88.8% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 39.9% |
| Exploration steps re-deriving facts from earlier questions | 88.3% |
| ...as share of all steps | 37.8% |
| Repeated identical actions within a question | 93 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 38.4% | 13.5% | 17.7% |
| value_probe | 1.5% | 2.2% | 2.4% |
| partial_query | 11.6% | 22.7% | 21.1% |
| final_draft | 20.5% | 43.0% | 46.9% |
| error_recovery | 6.9% | 7.9% | 4.5% |
| submit | 21.1% | 10.7% | 7.5% |
| format_error | 0.0% | 0.0% | 0.0% |
