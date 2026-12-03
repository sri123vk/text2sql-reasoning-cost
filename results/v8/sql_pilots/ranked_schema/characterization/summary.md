| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 47.7% |
| Mean / median steps per task | 3.96 / 4.0 |
| Mean prompt tokens per task | 5629 |
| Mean completion tokens per task | 120 |
| Prompt tokens that re-read earlier context | 76.2% |
| Prompt tokens served from prefix cache | 86.6% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 30.5% |
| Exploration steps re-deriving facts from earlier questions | 81.9% |
| ...as share of all steps | 30.9% |
| Repeated identical actions within a question | 79 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 28.2% | 7.0% | 10.1% |
| value_probe | 2.4% | 2.1% | 2.5% |
| partial_query | 11.6% | 14.8% | 14.8% |
| final_draft | 13.5% | 20.5% | 24.4% |
| error_recovery | 14.5% | 10.7% | 8.4% |
| submit | 29.9% | 44.7% | 39.7% |
| format_error | 0.0% | 0.0% | 0.0% |
