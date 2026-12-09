| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 43.9% |
| Mean / median steps per task | 3.95 / 4.0 |
| Mean prompt tokens per task | 9542 |
| Mean completion tokens per task | 251 |
| Prompt tokens that re-read earlier context | 64.1% |
| Prompt tokens served from prefix cache | 92.0% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 24.5% |
| Exploration steps re-deriving facts from earlier questions | 44.2% |
| ...as share of all steps | 12.9% |
| Repeated identical actions within a question | 25 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 22.5% | 10.4% | 14.9% |
| value_probe | 2.1% | 2.1% | 2.0% |
| partial_query | 19.9% | 22.6% | 25.5% |
| final_draft | 18.3% | 23.1% | 27.4% |
| error_recovery | 12.7% | 13.2% | 10.3% |
| submit | 24.5% | 28.6% | 19.9% |
| format_error | 0.0% | 0.0% | 0.0% |
