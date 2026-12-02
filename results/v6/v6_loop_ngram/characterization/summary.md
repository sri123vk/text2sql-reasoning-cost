| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 43.0% |
| Mean / median steps per task | 5.66 / 5.0 |
| Mean prompt tokens per task | 5718 |
| Mean completion tokens per task | 487 |
| Prompt tokens that re-read earlier context | 78.8% |
| Prompt tokens served from prefix cache | 81.7% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 48.8% |
| Exploration steps re-deriving facts from earlier questions | 92.0% |
| ...as share of all steps | 46.5% |
| Repeated identical actions within a question | 166 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 47.1% | 36.3% | 43.7% |
| value_probe | 1.7% | 1.8% | 2.0% |
| partial_query | 12.0% | 16.6% | 16.4% |
| final_draft | 13.0% | 16.8% | 16.9% |
| error_recovery | 10.3% | 10.9% | 8.0% |
| submit | 15.7% | 17.5% | 13.0% |
| format_error | 0.2% | 0.1% | 0.1% |
