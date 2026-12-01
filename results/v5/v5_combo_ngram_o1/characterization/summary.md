| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.2% |
| Mean / median steps per task | 3.74 / 3.0 |
| Mean prompt tokens per task | 4432 |
| Mean completion tokens per task | 300 |
| Prompt tokens that re-read earlier context | 73.9% |
| Prompt tokens served from prefix cache | 87.5% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 28.4% |
| Exploration steps re-deriving facts from earlier questions | 81.1% |
| ...as share of all steps | 23.6% |
| Repeated identical actions within a question | 59 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.9% | 17.3% | 21.1% |
| value_probe | 2.6% | 2.5% | 2.6% |
| partial_query | 16.5% | 19.9% | 21.3% |
| final_draft | 21.0% | 26.2% | 29.4% |
| error_recovery | 8.3% | 9.2% | 7.6% |
| submit | 25.8% | 24.9% | 18.0% |
| format_error | 0.0% | 0.0% | 0.0% |
