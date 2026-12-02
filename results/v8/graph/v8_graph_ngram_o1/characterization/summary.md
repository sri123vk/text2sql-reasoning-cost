| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 53.0% |
| Mean / median steps per task | 3.12 / 2.0 |
| Mean prompt tokens per task | 4969 |
| Mean completion tokens per task | 199 |
| Prompt tokens that re-read earlier context | 65.3% |
| Prompt tokens served from prefix cache | 91.1% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 17.0% |
| Exploration steps re-deriving facts from earlier questions | 67.9% |
| ...as share of all steps | 13.0% |
| Repeated identical actions within a question | 55 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 15.2% | 12.5% | 13.1% |
| value_probe | 1.8% | 2.0% | 2.1% |
| partial_query | 14.3% | 23.4% | 23.9% |
| final_draft | 25.9% | 40.0% | 44.9% |
| error_recovery | 11.8% | 17.0% | 11.3% |
| submit | 30.9% | 5.0% | 4.8% |
| format_error | 0.0% | 0.0% | 0.0% |
