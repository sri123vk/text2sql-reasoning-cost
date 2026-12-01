| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.5% |
| Mean / median steps per task | 3.75 / 3.0 |
| Mean prompt tokens per task | 6397 |
| Mean completion tokens per task | 286 |
| Prompt tokens that re-read earlier context | 53.7% |
| Prompt tokens served from prefix cache | 69.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 28.2% |
| Exploration steps re-deriving facts from earlier questions | 81.8% |
| ...as share of all steps | 23.2% |
| Repeated identical actions within a question | 86 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.5% | 17.2% | 18.3% |
| value_probe | 2.7% | 2.6% | 2.8% |
| partial_query | 16.8% | 20.6% | 21.6% |
| final_draft | 21.4% | 27.2% | 28.4% |
| error_recovery | 8.6% | 10.0% | 10.3% |
| submit | 24.9% | 22.4% | 18.7% |
| format_error | 0.0% | 0.0% | 0.0% |
