| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.0% |
| Mean / median steps per task | 3.60 / 3.0 |
| Mean prompt tokens per task | 4653 |
| Mean completion tokens per task | 222 |
| Prompt tokens that re-read earlier context | 69.3% |
| Prompt tokens served from prefix cache | 87.5% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 28.1% |
| Exploration steps re-deriving facts from earlier questions | 81.4% |
| ...as share of all steps | 23.5% |
| Repeated identical actions within a question | 61 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 26.1% | 22.2% | 22.3% |
| value_probe | 2.0% | 2.4% | 2.4% |
| partial_query | 13.1% | 20.3% | 20.2% |
| final_draft | 21.9% | 35.1% | 34.6% |
| error_recovery | 10.3% | 14.7% | 14.4% |
| submit | 26.6% | 5.3% | 6.0% |
| format_error | 0.0% | 0.0% | 0.0% |
