| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 45.5% |
| Mean / median steps per task | 3.03 / 2.0 |
| Mean prompt tokens per task | 12693 |
| Mean completion tokens per task | 317 |
| Prompt tokens that re-read earlier context | 56.3% |
| Prompt tokens served from prefix cache | 96.9% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 9.0% |
| Exploration steps re-deriving facts from earlier questions | 51.4% |
| ...as share of all steps | 6.0% |
| Repeated identical actions within a question | 187 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 7.9% | 7.0% | 7.1% |
| value_probe | 1.2% | 0.8% | 1.0% |
| partial_query | 16.9% | 19.7% | 23.8% |
| final_draft | 22.2% | 19.0% | 25.3% |
| error_recovery | 25.4% | 33.8% | 24.9% |
| submit | 26.5% | 19.7% | 17.8% |
| format_error | 0.0% | 0.0% | 0.0% |
