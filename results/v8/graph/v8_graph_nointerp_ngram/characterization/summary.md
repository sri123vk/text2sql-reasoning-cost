| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 55.0% |
| Mean / median steps per task | 3.07 / 2.0 |
| Mean prompt tokens per task | 4803 |
| Mean completion tokens per task | 192 |
| Prompt tokens that re-read earlier context | 65.2% |
| Prompt tokens served from prefix cache | 91.1% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 14.7% |
| Exploration steps re-deriving facts from earlier questions | 62.7% |
| ...as share of all steps | 11.3% |
| Repeated identical actions within a question | 49 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 13.3% | 11.1% | 11.2% |
| value_probe | 1.4% | 1.5% | 1.4% |
| partial_query | 15.3% | 24.3% | 24.4% |
| final_draft | 27.3% | 45.1% | 48.7% |
| error_recovery | 10.8% | 13.8% | 10.0% |
| submit | 31.9% | 4.3% | 4.2% |
| format_error | 0.0% | 0.0% | 0.0% |
