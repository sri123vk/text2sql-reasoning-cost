| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.7% |
| Mean / median steps per task | 3.79 / 3.0 |
| Mean prompt tokens per task | 4537 |
| Mean completion tokens per task | 302 |
| Prompt tokens that re-read earlier context | 73.8% |
| Prompt tokens served from prefix cache | 86.7% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 28.8% |
| Exploration steps re-deriving facts from earlier questions | 82.4% |
| ...as share of all steps | 23.2% |
| Repeated identical actions within a question | 58 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.8% | 16.6% | 21.0% |
| value_probe | 3.0% | 2.5% | 2.4% |
| partial_query | 16.9% | 20.6% | 21.5% |
| final_draft | 21.4% | 26.3% | 29.6% |
| error_recovery | 8.0% | 9.5% | 7.4% |
| submit | 24.9% | 24.5% | 18.1% |
| format_error | 0.0% | 0.0% | 0.0% |
