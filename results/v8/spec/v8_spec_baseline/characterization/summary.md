| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 42.5% |
| Mean / median steps per task | 4.66 / 3.0 |
| Mean prompt tokens per task | 10616 |
| Mean completion tokens per task | 342 |
| Prompt tokens that re-read earlier context | 81.9% |
| Prompt tokens served from prefix cache | 83.5% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 21.3% |
| Exploration steps re-deriving facts from earlier questions | 74.5% |
| ...as share of all steps | 16.2% |
| Repeated identical actions within a question | 583 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 18.7% | 9.7% | 10.5% |
| value_probe | 2.7% | 2.2% | 2.2% |
| partial_query | 15.8% | 18.3% | 18.7% |
| final_draft | 18.7% | 21.5% | 21.2% |
| error_recovery | 24.4% | 27.9% | 27.3% |
| submit | 19.8% | 20.4% | 20.1% |
| format_error | 0.0% | 0.0% | 0.0% |
