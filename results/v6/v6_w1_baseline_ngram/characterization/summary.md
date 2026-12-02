| Metric | Value |
|---|---|
| Tasks | 60 |
| Execution accuracy | 40.0% |
| Mean / median steps per task | 6.55 / 6.0 |
| Mean prompt tokens per task | 13387 |
| Mean completion tokens per task | 570 |
| Prompt tokens that re-read earlier context | 83.3% |
| Prompt tokens served from prefix cache | 84.4% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 42.5% |
| Exploration steps re-deriving facts from earlier questions | 86.7% |
| ...as share of all steps | 41.5% |
| Repeated identical actions within a question | 79 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 40.7% | 31.7% | 40.4% |
| value_probe | 1.8% | 2.1% | 2.5% |
| partial_query | 13.5% | 17.0% | 17.9% |
| final_draft | 14.2% | 18.4% | 16.5% |
| error_recovery | 16.3% | 16.8% | 11.0% |
| submit | 13.5% | 14.0% | 11.7% |
| format_error | 0.0% | 0.0% | 0.0% |
