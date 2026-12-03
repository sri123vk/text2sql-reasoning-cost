| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 53.0% |
| Mean / median steps per task | 3.37 / 3.0 |
| Mean prompt tokens per task | 8939 |
| Mean completion tokens per task | 248 |
| Prompt tokens that re-read earlier context | 63.3% |
| Prompt tokens served from prefix cache | 94.9% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 18.5% |
| Exploration steps re-deriving facts from earlier questions | 73.3% |
| ...as share of all steps | 15.6% |
| Repeated identical actions within a question | 66 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.0% | 7.0% | 9.4% |
| value_probe | 1.4% | 1.2% | 1.6% |
| partial_query | 17.2% | 19.9% | 23.0% |
| final_draft | 23.6% | 27.9% | 33.9% |
| error_recovery | 12.8% | 14.8% | 11.5% |
| submit | 27.9% | 29.2% | 20.7% |
| format_error | 0.0% | 0.0% | 0.0% |
