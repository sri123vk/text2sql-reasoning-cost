| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 53.5% |
| Mean / median steps per task | 4.31 / 4.0 |
| Mean prompt tokens per task | 6799 |
| Mean completion tokens per task | 125 |
| Prompt tokens that re-read earlier context | 73.7% |
| Prompt tokens served from prefix cache | 88.1% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 40.2% |
| Exploration steps re-deriving facts from earlier questions | 88.0% |
| ...as share of all steps | 37.2% |
| Repeated identical actions within a question | 91 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 38.0% | 9.8% | 15.4% |
| value_probe | 2.2% | 2.1% | 2.7% |
| partial_query | 11.4% | 18.5% | 19.5% |
| final_draft | 19.9% | 29.2% | 39.6% |
| error_recovery | 6.9% | 8.9% | 4.5% |
| submit | 21.7% | 31.5% | 18.3% |
| format_error | 0.0% | 0.0% | 0.0% |
