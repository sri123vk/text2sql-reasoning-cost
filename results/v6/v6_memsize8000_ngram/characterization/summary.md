| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 51.0% |
| Mean / median steps per task | 3.27 / 3.0 |
| Mean prompt tokens per task | 4999 |
| Mean completion tokens per task | 202 |
| Prompt tokens that re-read earlier context | 65.7% |
| Prompt tokens served from prefix cache | 91.4% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 19.4% |
| Exploration steps re-deriving facts from earlier questions | 71.3% |
| ...as share of all steps | 15.3% |
| Repeated identical actions within a question | 62 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.6% | 13.8% | 14.5% |
| value_probe | 1.8% | 1.9% | 2.0% |
| partial_query | 15.2% | 23.4% | 24.3% |
| final_draft | 24.8% | 37.8% | 42.7% |
| error_recovery | 11.1% | 17.3% | 11.3% |
| submit | 29.4% | 5.8% | 5.2% |
| format_error | 0.0% | 0.0% | 0.0% |
