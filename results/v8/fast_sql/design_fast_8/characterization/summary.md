| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 44.9% |
| Mean / median steps per task | 4.98 / 5.0 |
| Mean prompt tokens per task | 7864 |
| Mean completion tokens per task | 133 |
| Prompt tokens that re-read earlier context | 77.8% |
| Prompt tokens served from prefix cache | 86.2% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 39.8% |
| Exploration steps re-deriving facts from earlier questions | 63.4% |
| ...as share of all steps | 27.7% |
| Repeated identical actions within a question | 38 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 37.7% | 10.4% | 16.9% |
| value_probe | 2.0% | 2.3% | 2.4% |
| partial_query | 16.6% | 26.6% | 25.2% |
| final_draft | 15.8% | 24.5% | 33.0% |
| error_recovery | 10.2% | 9.4% | 6.2% |
| submit | 17.6% | 26.8% | 16.3% |
| format_error | 0.0% | 0.0% | 0.0% |
