| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 45.5% |
| Mean / median steps per task | 5.02 / 4.0 |
| Mean prompt tokens per task | 8250 |
| Mean completion tokens per task | 515 |
| Prompt tokens that re-read earlier context | 82.5% |
| Prompt tokens served from prefix cache | 84.6% |
| LLM share of (LLM + DB) time | 97.4% |
| Exploration share of steps (schema + value probes) | 31.9% |
| Exploration steps re-deriving facts from earlier questions | 87.1% |
| ...as share of all steps | 27.2% |
| Repeated identical actions within a question | 370 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 30.0% | 23.2% | 23.3% |
| value_probe | 2.0% | 1.6% | 1.6% |
| partial_query | 12.5% | 14.2% | 14.2% |
| final_draft | 15.9% | 17.8% | 17.8% |
| error_recovery | 20.1% | 25.3% | 25.3% |
| submit | 19.5% | 18.0% | 17.9% |
| format_error | 0.0% | 0.0% | 0.0% |
