| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 49.0% |
| Mean / median steps per task | 3.70 / 3.0 |
| Mean prompt tokens per task | 4207 |
| Mean completion tokens per task | 289 |
| Prompt tokens that re-read earlier context | 72.6% |
| Prompt tokens served from prefix cache | 86.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 28.6% |
| Exploration steps re-deriving facts from earlier questions | 81.4% |
| ...as share of all steps | 22.9% |
| Repeated identical actions within a question | 63 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 26.5% | 17.3% | 17.6% |
| value_probe | 2.1% | 2.0% | 2.0% |
| partial_query | 16.9% | 19.6% | 19.6% |
| final_draft | 22.6% | 28.2% | 28.0% |
| error_recovery | 6.6% | 8.1% | 8.0% |
| submit | 25.4% | 24.7% | 24.7% |
| format_error | 0.0% | 0.0% | 0.0% |
