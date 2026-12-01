| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 46.5% |
| Mean / median steps per task | 3.69 / 3.0 |
| Mean prompt tokens per task | 4363 |
| Mean completion tokens per task | 292 |
| Prompt tokens that re-read earlier context | 73.2% |
| Prompt tokens served from prefix cache | 86.6% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 26.7% |
| Exploration steps re-deriving facts from earlier questions | 79.9% |
| ...as share of all steps | 21.8% |
| Repeated identical actions within a question | 67 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.0% | 16.1% | 16.4% |
| value_probe | 1.7% | 1.5% | 1.6% |
| partial_query | 17.5% | 20.5% | 20.3% |
| final_draft | 22.1% | 26.5% | 26.5% |
| error_recovery | 8.3% | 10.0% | 9.9% |
| submit | 25.4% | 25.4% | 25.2% |
| format_error | 0.0% | 0.0% | 0.0% |
