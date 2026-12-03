| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 44.2% |
| Mean / median steps per task | 6.39 / 5.0 |
| Mean prompt tokens per task | 7889 |
| Mean completion tokens per task | 562 |
| Prompt tokens that re-read earlier context | 84.0% |
| Prompt tokens served from prefix cache | 86.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 42.9% |
| Exploration steps re-deriving facts from earlier questions | 91.3% |
| ...as share of all steps | 41.2% |
| Repeated identical actions within a question | 393 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 41.5% | 30.7% | 30.8% |
| value_probe | 1.4% | 1.5% | 1.5% |
| partial_query | 12.7% | 16.4% | 16.5% |
| final_draft | 12.4% | 15.7% | 15.7% |
| error_recovery | 17.2% | 20.3% | 20.1% |
| submit | 14.8% | 15.4% | 15.3% |
| format_error | 0.0% | 0.0% | 0.0% |
