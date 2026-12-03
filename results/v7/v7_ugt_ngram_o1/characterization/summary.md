| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 51.7% |
| Mean / median steps per task | 3.42 / 3.0 |
| Mean prompt tokens per task | 9145 |
| Mean completion tokens per task | 245 |
| Prompt tokens that re-read earlier context | 63.8% |
| Prompt tokens served from prefix cache | 94.8% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 20.3% |
| Exploration steps re-deriving facts from earlier questions | 74.7% |
| ...as share of all steps | 17.2% |
| Repeated identical actions within a question | 113 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 18.6% | 7.4% | 10.2% |
| value_probe | 1.7% | 1.2% | 1.4% |
| partial_query | 17.9% | 21.6% | 24.2% |
| final_draft | 23.6% | 28.9% | 34.3% |
| error_recovery | 10.3% | 11.6% | 8.9% |
| submit | 27.9% | 29.4% | 21.0% |
| format_error | 0.0% | 0.0% | 0.0% |
