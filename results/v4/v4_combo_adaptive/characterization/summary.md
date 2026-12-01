| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.0% |
| Mean / median steps per task | 3.91 / 3.0 |
| Mean prompt tokens per task | 4738 |
| Mean completion tokens per task | 246 |
| Prompt tokens that re-read earlier context | 74.0% |
| Prompt tokens served from prefix cache | 86.4% |
| LLM share of (LLM + DB) time | 99.1% |
| Exploration share of steps (schema + value probes) | 28.2% |
| Exploration steps re-deriving facts from earlier questions | 82.4% |
| ...as share of all steps | 24.7% |
| Repeated identical actions within a question | 63 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 26.2% | 13.2% | 13.8% |
| value_probe | 2.0% | 1.7% | 1.7% |
| partial_query | 18.4% | 20.0% | 20.1% |
| final_draft | 20.5% | 25.7% | 25.4% |
| error_recovery | 8.2% | 10.2% | 10.1% |
| submit | 24.7% | 29.2% | 28.9% |
| format_error | 0.0% | 0.0% | 0.0% |
