| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 46.9% |
| Mean / median steps per task | 4.72 / 4.0 |
| Mean prompt tokens per task | 7391 |
| Mean completion tokens per task | 132 |
| Prompt tokens that re-read earlier context | 77.7% |
| Prompt tokens served from prefix cache | 85.9% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 36.9% |
| Exploration steps re-deriving facts from earlier questions | 62.1% |
| ...as share of all steps | 25.5% |
| Repeated identical actions within a question | 28 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 35.2% | 9.2% | 15.2% |
| value_probe | 1.7% | 1.7% | 1.7% |
| partial_query | 16.0% | 24.9% | 24.0% |
| final_draft | 15.8% | 23.1% | 30.2% |
| error_recovery | 11.2% | 10.1% | 5.8% |
| submit | 20.1% | 30.8% | 23.1% |
| format_error | 0.0% | 0.0% | 0.0% |
