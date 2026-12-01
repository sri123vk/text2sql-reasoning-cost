| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.7% |
| Mean / median steps per task | 4.44 / 4.0 |
| Mean prompt tokens per task | 6957 |
| Mean completion tokens per task | 123 |
| Prompt tokens that re-read earlier context | 74.5% |
| Prompt tokens served from prefix cache | 87.8% |
| LLM share of (LLM + DB) time | 99.2% |
| Exploration share of steps (schema + value probes) | 39.1% |
| Exploration steps re-deriving facts from earlier questions | 88.3% |
| ...as share of all steps | 37.4% |
| Repeated identical actions within a question | 97 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 37.8% | 9.9% | 15.4% |
| value_probe | 1.4% | 1.4% | 1.9% |
| partial_query | 12.5% | 18.5% | 20.9% |
| final_draft | 19.6% | 30.4% | 38.9% |
| error_recovery | 7.5% | 6.9% | 4.3% |
| submit | 21.3% | 32.8% | 18.6% |
| format_error | 0.0% | 0.0% | 0.0% |
