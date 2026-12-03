| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 47.7% |
| Mean / median steps per task | 4.61 / 4.0 |
| Mean prompt tokens per task | 8005 |
| Mean completion tokens per task | 129 |
| Prompt tokens that re-read earlier context | 75.9% |
| Prompt tokens served from prefix cache | 88.3% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 40.5% |
| Exploration steps re-deriving facts from earlier questions | 85.4% |
| ...as share of all steps | 36.9% |
| Repeated identical actions within a question | 85 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 38.2% | 10.3% | 15.5% |
| value_probe | 2.3% | 2.3% | 3.0% |
| partial_query | 12.3% | 17.9% | 19.5% |
| final_draft | 17.9% | 28.8% | 38.6% |
| error_recovery | 8.8% | 8.1% | 5.1% |
| submit | 20.4% | 32.7% | 18.3% |
| format_error | 0.0% | 0.0% | 0.0% |
