| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 53.2% |
| Mean / median steps per task | 4.35 / 4.0 |
| Mean prompt tokens per task | 6760 |
| Mean completion tokens per task | 121 |
| Prompt tokens that re-read earlier context | 74.2% |
| Prompt tokens served from prefix cache | 88.0% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 40.8% |
| Exploration steps re-deriving facts from earlier questions | 89.1% |
| ...as share of all steps | 38.5% |
| Repeated identical actions within a question | 86 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 38.8% | 10.3% | 16.3% |
| value_probe | 2.1% | 1.9% | 2.5% |
| partial_query | 11.4% | 17.6% | 18.7% |
| final_draft | 19.2% | 30.9% | 39.8% |
| error_recovery | 6.9% | 6.5% | 4.0% |
| submit | 21.6% | 32.8% | 18.7% |
| format_error | 0.0% | 0.0% | 0.0% |
