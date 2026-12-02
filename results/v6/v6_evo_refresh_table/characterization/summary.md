| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 29.6% |
| Mean / median steps per task | 4.53 / 4.0 |
| Mean prompt tokens per task | 7085 |
| Mean completion tokens per task | 488 |
| Prompt tokens that re-read earlier context | 81.6% |
| Prompt tokens served from prefix cache | 89.1% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 29.0% |
| Exploration steps re-deriving facts from earlier questions | 81.9% |
| ...as share of all steps | 23.4% |
| Repeated identical actions within a question | 276 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 26.2% | 20.2% | 20.3% |
| value_probe | 2.8% | 2.4% | 2.4% |
| partial_query | 17.1% | 20.1% | 20.1% |
| final_draft | 19.5% | 21.6% | 21.4% |
| error_recovery | 13.6% | 17.9% | 18.0% |
| submit | 20.8% | 17.8% | 17.8% |
| format_error | 0.0% | 0.0% | 0.0% |
