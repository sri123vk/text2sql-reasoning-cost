| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.7% |
| Mean / median steps per task | 3.11 / 2.0 |
| Mean prompt tokens per task | 8245 |
| Mean completion tokens per task | 251 |
| Prompt tokens that re-read earlier context | 60.6% |
| Prompt tokens served from prefix cache | 94.4% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 14.8% |
| Exploration steps re-deriving facts from earlier questions | 61.1% |
| ...as share of all steps | 10.4% |
| Repeated identical actions within a question | 71 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 13.0% | 5.1% | 6.9% |
| value_probe | 1.8% | 1.6% | 1.9% |
| partial_query | 17.1% | 19.6% | 23.0% |
| final_draft | 26.2% | 31.3% | 37.6% |
| error_recovery | 11.2% | 11.6% | 8.8% |
| submit | 30.8% | 30.9% | 21.8% |
| format_error | 0.0% | 0.0% | 0.0% |
