| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.2% |
| Mean / median steps per task | 3.05 / 2.0 |
| Mean prompt tokens per task | 3154 |
| Mean completion tokens per task | 181 |
| Prompt tokens that re-read earlier context | 64.6% |
| Prompt tokens served from prefix cache | 88.4% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 14.4% |
| Exploration steps re-deriving facts from earlier questions | 65.8% |
| ...as share of all steps | 11.0% |
| Repeated identical actions within a question | 48 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 12.7% | 9.6% | 10.8% |
| value_probe | 1.7% | 1.8% | 1.8% |
| partial_query | 15.7% | 24.3% | 25.8% |
| final_draft | 26.9% | 41.8% | 44.8% |
| error_recovery | 11.8% | 16.2% | 11.3% |
| submit | 31.2% | 6.3% | 5.4% |
| format_error | 0.0% | 0.0% | 0.0% |
