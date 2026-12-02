| Metric | Value |
|---|---|
| Tasks | 60 |
| Execution accuracy | 51.7% |
| Mean / median steps per task | 3.03 / 3.0 |
| Mean prompt tokens per task | 10085 |
| Mean completion tokens per task | 218 |
| Prompt tokens that re-read earlier context | 59.2% |
| Prompt tokens served from prefix cache | 94.2% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 14.8% |
| Exploration steps re-deriving facts from earlier questions | 58.6% |
| ...as share of all steps | 9.3% |
| Repeated identical actions within a question | 8 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 12.1% | 4.4% | 6.3% |
| value_probe | 2.7% | 2.5% | 3.3% |
| partial_query | 15.4% | 17.3% | 19.8% |
| final_draft | 26.4% | 30.9% | 38.1% |
| error_recovery | 11.0% | 11.8% | 8.6% |
| submit | 32.4% | 33.0% | 24.0% |
| format_error | 0.0% | 0.0% | 0.0% |
