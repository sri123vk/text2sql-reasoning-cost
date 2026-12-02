| Metric | Value |
|---|---|
| Tasks | 60 |
| Execution accuracy | 36.7% |
| Mean / median steps per task | 6.85 / 6.0 |
| Mean prompt tokens per task | 16627 |
| Mean completion tokens per task | 575 |
| Prompt tokens that re-read earlier context | 83.7% |
| Prompt tokens served from prefix cache | 84.6% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 45.7% |
| Exploration steps re-deriving facts from earlier questions | 88.8% |
| ...as share of all steps | 42.3% |
| Repeated identical actions within a question | 89 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 40.9% | 32.7% | 32.6% |
| value_probe | 4.9% | 5.2% | 5.6% |
| partial_query | 12.2% | 17.7% | 17.8% |
| final_draft | 14.4% | 16.0% | 16.1% |
| error_recovery | 15.1% | 15.4% | 15.2% |
| submit | 12.7% | 12.9% | 12.6% |
| format_error | 0.0% | 0.0% | 0.0% |
