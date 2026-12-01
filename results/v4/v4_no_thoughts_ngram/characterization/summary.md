| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 45.7% |
| Mean / median steps per task | 6.32 / 5.0 |
| Mean prompt tokens per task | 6889 |
| Mean completion tokens per task | 160 |
| Prompt tokens that re-read earlier context | 80.2% |
| Prompt tokens served from prefix cache | 82.8% |
| LLM share of (LLM + DB) time | 19.8% |
| Exploration share of steps (schema + value probes) | 46.0% |
| Exploration steps re-deriving facts from earlier questions | 93.0% |
| ...as share of all steps | 46.5% |
| Repeated identical actions within a question | 371 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 44.1% | 14.2% | 38.8% |
| value_probe | 1.9% | 2.1% | 11.2% |
| partial_query | 12.6% | 20.1% | 15.3% |
| final_draft | 12.3% | 21.0% | 17.2% |
| error_recovery | 13.2% | 15.8% | 7.0% |
| submit | 15.9% | 26.8% | 10.6% |
| format_error | 0.0% | 0.0% | 0.0% |
