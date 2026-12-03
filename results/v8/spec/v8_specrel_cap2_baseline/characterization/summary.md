| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 40.2% |
| Mean / median steps per task | 5.27 / 4.0 |
| Mean prompt tokens per task | 9935 |
| Mean completion tokens per task | 354 |
| Prompt tokens that re-read earlier context | 83.3% |
| Prompt tokens served from prefix cache | 85.0% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 24.4% |
| Exploration steps re-deriving facts from earlier questions | 81.5% |
| ...as share of all steps | 21.0% |
| Repeated identical actions within a question | 635 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 21.7% | 10.1% | 10.8% |
| value_probe | 2.7% | 2.3% | 2.3% |
| partial_query | 17.0% | 20.6% | 20.7% |
| final_draft | 17.2% | 19.8% | 19.5% |
| error_recovery | 24.8% | 29.9% | 29.5% |
| submit | 16.6% | 17.3% | 17.1% |
| format_error | 0.0% | 0.0% | 0.0% |
