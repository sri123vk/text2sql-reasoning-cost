| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 42.2% |
| Mean / median steps per task | 4.58 / 3.0 |
| Mean prompt tokens per task | 10267 |
| Mean completion tokens per task | 344 |
| Prompt tokens that re-read earlier context | 81.4% |
| Prompt tokens served from prefix cache | 83.1% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 20.2% |
| Exploration steps re-deriving facts from earlier questions | 72.9% |
| ...as share of all steps | 15.5% |
| Repeated identical actions within a question | 515 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.4% | 8.8% | 9.5% |
| value_probe | 2.8% | 2.1% | 2.1% |
| partial_query | 17.4% | 20.2% | 20.5% |
| final_draft | 18.0% | 19.2% | 19.1% |
| error_recovery | 23.3% | 25.6% | 25.0% |
| submit | 21.1% | 23.9% | 23.7% |
| format_error | 0.1% | 0.2% | 0.2% |
