| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.8% |
| Mean / median steps per task | 3.27 / 2.0 |
| Mean prompt tokens per task | 5086 |
| Mean completion tokens per task | 201 |
| Prompt tokens that re-read earlier context | 66.8% |
| Prompt tokens served from prefix cache | 91.3% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 19.6% |
| Exploration steps re-deriving facts from earlier questions | 70.3% |
| ...as share of all steps | 15.4% |
| Repeated identical actions within a question | 45 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.4% | 13.7% | 14.7% |
| value_probe | 2.2% | 2.5% | 2.5% |
| partial_query | 14.4% | 23.1% | 23.5% |
| final_draft | 24.5% | 38.5% | 42.2% |
| error_recovery | 11.7% | 17.0% | 12.1% |
| submit | 29.8% | 5.2% | 5.0% |
| format_error | 0.0% | 0.0% | 0.0% |
