| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 30.2% |
| Mean / median steps per task | 5.34 / 4.0 |
| Mean prompt tokens per task | 8547 |
| Mean completion tokens per task | 542 |
| Prompt tokens that re-read earlier context | 83.6% |
| Prompt tokens served from prefix cache | 89.3% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 34.0% |
| Exploration steps re-deriving facts from earlier questions | 86.0% |
| ...as share of all steps | 30.5% |
| Repeated identical actions within a question | 414 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 32.2% | 26.3% | 26.5% |
| value_probe | 1.8% | 1.4% | 1.4% |
| partial_query | 14.7% | 17.0% | 17.1% |
| final_draft | 15.7% | 17.8% | 17.7% |
| error_recovery | 17.4% | 19.8% | 19.6% |
| submit | 18.1% | 17.1% | 17.1% |
| format_error | 0.1% | 0.5% | 0.5% |
