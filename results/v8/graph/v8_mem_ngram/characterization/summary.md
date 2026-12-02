| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 51.3% |
| Mean / median steps per task | 3.29 / 3.0 |
| Mean prompt tokens per task | 4924 |
| Mean completion tokens per task | 199 |
| Prompt tokens that re-read earlier context | 66.1% |
| Prompt tokens served from prefix cache | 91.0% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 19.6% |
| Exploration steps re-deriving facts from earlier questions | 73.1% |
| ...as share of all steps | 15.8% |
| Repeated identical actions within a question | 56 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.6% | 14.4% | 15.0% |
| value_probe | 2.0% | 2.2% | 2.0% |
| partial_query | 15.2% | 23.5% | 25.0% |
| final_draft | 24.7% | 38.7% | 41.8% |
| error_recovery | 11.6% | 15.9% | 11.2% |
| submit | 28.9% | 5.4% | 4.9% |
| format_error | 0.0% | 0.0% | 0.0% |
