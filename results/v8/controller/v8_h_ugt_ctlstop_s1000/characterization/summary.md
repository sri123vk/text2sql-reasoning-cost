| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 50.0% |
| Mean / median steps per task | 3.47 / 3.0 |
| Mean prompt tokens per task | 8153 |
| Mean completion tokens per task | 261 |
| Prompt tokens that re-read earlier context | 62.6% |
| Prompt tokens served from prefix cache | 94.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 20.6% |
| Exploration steps re-deriving facts from earlier questions | 67.2% |
| ...as share of all steps | 15.6% |
| Repeated identical actions within a question | 61 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 19.2% | 7.7% | 10.9% |
| value_probe | 1.3% | 1.1% | 1.6% |
| partial_query | 17.3% | 21.3% | 24.3% |
| final_draft | 22.0% | 25.9% | 32.0% |
| error_recovery | 13.0% | 18.9% | 12.6% |
| submit | 27.1% | 25.2% | 18.6% |
| format_error | 0.0% | 0.0% | 0.0% |
