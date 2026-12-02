| Metric | Value |
|---|---|
| Tasks | 60 |
| Execution accuracy | 38.3% |
| Mean / median steps per task | 3.68 / 3.0 |
| Mean prompt tokens per task | 6148 |
| Mean completion tokens per task | 282 |
| Prompt tokens that re-read earlier context | 72.1% |
| Prompt tokens served from prefix cache | 83.5% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 24.9% |
| Exploration steps re-deriving facts from earlier questions | 69.2% |
| ...as share of all steps | 16.3% |
| Repeated identical actions within a question | 11 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 21.7% | 14.5% | 18.1% |
| value_probe | 3.2% | 3.1% | 3.3% |
| partial_query | 17.2% | 20.6% | 21.7% |
| final_draft | 23.5% | 27.5% | 31.7% |
| error_recovery | 7.2% | 8.4% | 6.1% |
| submit | 27.1% | 25.9% | 19.0% |
| format_error | 0.0% | 0.0% | 0.0% |
