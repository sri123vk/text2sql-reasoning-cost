| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.5% |
| Mean / median steps per task | 3.30 / 3.0 |
| Mean prompt tokens per task | 3377 |
| Mean completion tokens per task | 263 |
| Prompt tokens that re-read earlier context | 71.2% |
| Prompt tokens served from prefix cache | 87.6% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 16.5% |
| Exploration steps re-deriving facts from earlier questions | 68.0% |
| ...as share of all steps | 12.6% |
| Repeated identical actions within a question | 92 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 14.4% | 8.4% | 8.7% |
| value_probe | 2.1% | 1.8% | 1.8% |
| partial_query | 18.8% | 21.9% | 21.8% |
| final_draft | 25.2% | 29.0% | 28.9% |
| error_recovery | 11.6% | 12.2% | 12.1% |
| submit | 27.9% | 26.8% | 26.7% |
| format_error | 0.0% | 0.0% | 0.0% |
