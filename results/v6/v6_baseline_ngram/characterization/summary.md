| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.2% |
| Mean / median steps per task | 6.63 / 5.0 |
| Mean prompt tokens per task | 9488 |
| Mean completion tokens per task | 589 |
| Prompt tokens that re-read earlier context | 84.5% |
| Prompt tokens served from prefix cache | 86.1% |
| LLM share of (LLM + DB) time | 99.3% |
| Exploration share of steps (schema + value probes) | 44.0% |
| Exploration steps re-deriving facts from earlier questions | 92.6% |
| ...as share of all steps | 42.9% |
| Repeated identical actions within a question | 499 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 42.0% | 31.4% | 40.9% |
| value_probe | 2.0% | 2.1% | 2.2% |
| partial_query | 12.9% | 16.4% | 16.6% |
| final_draft | 13.2% | 16.7% | 17.1% |
| error_recovery | 15.9% | 18.5% | 11.5% |
| submit | 14.1% | 14.8% | 11.6% |
| format_error | 0.0% | 0.0% | 0.0% |
