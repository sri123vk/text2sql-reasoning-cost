| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.8% |
| Mean / median steps per task | 3.11 / 3.0 |
| Mean prompt tokens per task | 6416 |
| Mean completion tokens per task | 114 |
| Prompt tokens that re-read earlier context | 66.1% |
| Prompt tokens served from prefix cache | 80.9% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 19.1% |
| Exploration steps re-deriving facts from earlier questions | 66.7% |
| ...as share of all steps | 13.9% |
| Repeated identical actions within a question | 82 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.6% | 3.9% | 5.4% |
| value_probe | 1.5% | 1.1% | 1.7% |
| partial_query | 14.3% | 16.5% | 20.3% |
| final_draft | 26.8% | 32.8% | 46.9% |
| error_recovery | 9.5% | 8.9% | 4.7% |
| submit | 30.3% | 36.8% | 20.9% |
| format_error | 0.0% | 0.0% | 0.0% |
