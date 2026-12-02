| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 51.5% |
| Mean / median steps per task | 3.05 / 2.0 |
| Mean prompt tokens per task | 4566 |
| Mean completion tokens per task | 189 |
| Prompt tokens that re-read earlier context | 64.1% |
| Prompt tokens served from prefix cache | 90.7% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 14.7% |
| Exploration steps re-deriving facts from earlier questions | 64.6% |
| ...as share of all steps | 11.3% |
| Repeated identical actions within a question | 49 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 13.1% | 10.7% | 11.0% |
| value_probe | 1.6% | 1.8% | 1.7% |
| partial_query | 15.7% | 24.7% | 24.8% |
| final_draft | 26.9% | 43.2% | 47.7% |
| error_recovery | 11.4% | 14.8% | 10.2% |
| submit | 31.3% | 4.7% | 4.6% |
| format_error | 0.0% | 0.0% | 0.0% |
