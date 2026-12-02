| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 43.2% |
| Mean / median steps per task | 5.87 / 5.0 |
| Mean prompt tokens per task | 6071 |
| Mean completion tokens per task | 354 |
| Prompt tokens that re-read earlier context | 78.1% |
| Prompt tokens served from prefix cache | 81.3% |
| LLM share of (LLM + DB) time | 99.4% |
| Exploration share of steps (schema + value probes) | 47.9% |
| Exploration steps re-deriving facts from earlier questions | 92.0% |
| ...as share of all steps | 45.6% |
| Repeated identical actions within a question | 146 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 45.2% | 30.8% | 38.5% |
| value_probe | 2.7% | 2.7% | 2.5% |
| partial_query | 12.7% | 18.2% | 18.1% |
| final_draft | 12.7% | 18.1% | 18.1% |
| error_recovery | 10.8% | 11.4% | 9.3% |
| submit | 16.0% | 18.8% | 13.5% |
| format_error | 0.0% | 0.0% | 0.0% |
