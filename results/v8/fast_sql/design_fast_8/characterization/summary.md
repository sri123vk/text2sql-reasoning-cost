| Metric | Value |
|---|---|
| Tasks | 54 |
| Execution accuracy | 50.0% |
| Mean / median steps per task | 4.74 / 4.0 |
| Mean prompt tokens per task | 8411 |
| Mean completion tokens per task | 135 |
| Prompt tokens that re-read earlier context | 77.0% |
| Prompt tokens served from prefix cache | 85.0% |
| LLM share of (LLM + DB) time | 99.4% |
| Exploration share of steps (schema + value probes) | 37.5% |
| Exploration steps re-deriving facts from earlier questions | 52.8% |
| ...as share of all steps | 21.9% |
| Repeated identical actions within a question | 14 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 36.3% | 9.4% | 17.6% |
| value_probe | 1.2% | 1.3% | 1.7% |
| partial_query | 17.6% | 30.8% | 27.4% |
| final_draft | 16.8% | 23.2% | 32.2% |
| error_recovery | 9.4% | 10.9% | 5.3% |
| submit | 18.8% | 24.4% | 15.8% |
| format_error | 0.0% | 0.0% | 0.0% |
