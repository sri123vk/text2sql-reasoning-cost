| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.7% |
| Mean / median steps per task | 4.55 / 4.0 |
| Mean prompt tokens per task | 5649 |
| Mean completion tokens per task | 319 |
| Prompt tokens that re-read earlier context | 75.5% |
| Prompt tokens served from prefix cache | 85.4% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 42.3% |
| Exploration steps re-deriving facts from earlier questions | 88.7% |
| ...as share of all steps | 36.9% |
| Repeated identical actions within a question | 53 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 40.0% | 26.6% | 33.1% |
| value_probe | 2.4% | 2.2% | 2.2% |
| partial_query | 13.3% | 16.8% | 17.4% |
| final_draft | 16.8% | 22.6% | 23.5% |
| error_recovery | 6.2% | 9.8% | 7.0% |
| submit | 21.4% | 22.0% | 16.8% |
| format_error | 0.0% | 0.0% | 0.0% |
