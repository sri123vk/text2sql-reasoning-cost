| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 53.5% |
| Mean / median steps per task | 3.23 / 2.0 |
| Mean prompt tokens per task | 5023 |
| Mean completion tokens per task | 204 |
| Prompt tokens that re-read earlier context | 65.6% |
| Prompt tokens served from prefix cache | 91.5% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 20.2% |
| Exploration steps re-deriving facts from earlier questions | 70.5% |
| ...as share of all steps | 15.2% |
| Repeated identical actions within a question | 56 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 18.2% | 15.8% | 15.9% |
| value_probe | 2.0% | 2.3% | 2.3% |
| partial_query | 14.2% | 21.9% | 22.5% |
| final_draft | 26.0% | 40.2% | 44.9% |
| error_recovery | 9.9% | 15.8% | 10.3% |
| submit | 29.6% | 4.0% | 4.1% |
| format_error | 0.0% | 0.0% | 0.0% |
