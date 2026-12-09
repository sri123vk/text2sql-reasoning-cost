| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 45.9% |
| Mean / median steps per task | 4.04 / 4.0 |
| Mean prompt tokens per task | 9714 |
| Mean completion tokens per task | 248 |
| Prompt tokens that re-read earlier context | 65.0% |
| Prompt tokens served from prefix cache | 92.1% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 25.3% |
| Exploration steps re-deriving facts from earlier questions | 48.8% |
| ...as share of all steps | 15.2% |
| Repeated identical actions within a question | 35 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 23.2% | 11.8% | 16.6% |
| value_probe | 2.0% | 2.1% | 2.0% |
| partial_query | 19.9% | 24.5% | 25.9% |
| final_draft | 18.9% | 23.8% | 27.6% |
| error_recovery | 12.6% | 13.1% | 10.0% |
| submit | 23.2% | 24.7% | 17.9% |
| format_error | 0.0% | 0.0% | 0.0% |
