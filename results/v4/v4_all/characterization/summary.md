| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 47.2% |
| Mean / median steps per task | 3.15 / 3.0 |
| Mean prompt tokens per task | 4387 |
| Mean completion tokens per task | 240 |
| Prompt tokens that re-read earlier context | 50.7% |
| Prompt tokens served from prefix cache | 67.5% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 15.5% |
| Exploration steps re-deriving facts from earlier questions | 69.0% |
| ...as share of all steps | 11.9% |
| Repeated identical actions within a question | 63 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 13.4% | 7.9% | 8.6% |
| value_probe | 2.2% | 1.8% | 2.0% |
| partial_query | 18.4% | 22.3% | 23.8% |
| final_draft | 25.0% | 30.0% | 31.8% |
| error_recovery | 12.1% | 13.3% | 14.3% |
| submit | 28.9% | 24.7% | 19.4% |
| format_error | 0.0% | 0.0% | 0.0% |
