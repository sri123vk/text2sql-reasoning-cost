| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.8% |
| Mean / median steps per task | 4.43 / 4.0 |
| Mean prompt tokens per task | 6876 |
| Mean completion tokens per task | 121 |
| Prompt tokens that re-read earlier context | 74.2% |
| Prompt tokens served from prefix cache | 88.0% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 40.6% |
| Exploration steps re-deriving facts from earlier questions | 89.3% |
| ...as share of all steps | 38.2% |
| Repeated identical actions within a question | 99 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 38.5% | 10.3% | 16.1% |
| value_probe | 2.2% | 2.2% | 2.8% |
| partial_query | 11.4% | 16.4% | 18.0% |
| final_draft | 19.6% | 30.5% | 39.9% |
| error_recovery | 7.0% | 6.8% | 4.4% |
| submit | 21.4% | 33.8% | 18.9% |
| format_error | 0.0% | 0.0% | 0.0% |
