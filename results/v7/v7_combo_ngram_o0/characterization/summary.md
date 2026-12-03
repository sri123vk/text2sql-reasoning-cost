| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 50.0% |
| Mean / median steps per task | 3.70 / 3.0 |
| Mean prompt tokens per task | 4412 |
| Mean completion tokens per task | 292 |
| Prompt tokens that re-read earlier context | 73.8% |
| Prompt tokens served from prefix cache | 86.6% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 27.5% |
| Exploration steps re-deriving facts from earlier questions | 80.9% |
| ...as share of all steps | 22.6% |
| Repeated identical actions within a question | 61 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.4% | 16.1% | 20.2% |
| value_probe | 2.2% | 1.8% | 1.9% |
| partial_query | 16.8% | 20.1% | 22.3% |
| final_draft | 21.1% | 26.4% | 29.5% |
| error_recovery | 8.7% | 10.3% | 8.1% |
| submit | 25.8% | 25.3% | 17.9% |
| format_error | 0.0% | 0.0% | 0.0% |
