| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 46.7% |
| Mean / median steps per task | 3.68 / 3.0 |
| Mean prompt tokens per task | 4567 |
| Mean completion tokens per task | 230 |
| Prompt tokens that re-read earlier context | 70.9% |
| Prompt tokens served from prefix cache | 87.7% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 21.9% |
| Exploration steps re-deriving facts from earlier questions | 78.4% |
| ...as share of all steps | 20.3% |
| Repeated identical actions within a question | 93 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 20.1% | 16.1% | 17.5% |
| value_probe | 1.8% | 2.0% | 1.8% |
| partial_query | 17.3% | 27.2% | 28.6% |
| final_draft | 21.1% | 31.9% | 34.6% |
| error_recovery | 14.6% | 19.1% | 13.7% |
| submit | 25.1% | 3.8% | 3.8% |
| format_error | 0.0% | 0.0% | 0.0% |
