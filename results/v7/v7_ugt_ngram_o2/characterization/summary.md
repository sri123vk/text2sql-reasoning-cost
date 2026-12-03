| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 54.0% |
| Mean / median steps per task | 3.45 / 3.0 |
| Mean prompt tokens per task | 8861 |
| Mean completion tokens per task | 259 |
| Prompt tokens that re-read earlier context | 63.1% |
| Prompt tokens served from prefix cache | 94.8% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 18.3% |
| Exploration steps re-deriving facts from earlier questions | 71.1% |
| ...as share of all steps | 14.8% |
| Repeated identical actions within a question | 96 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 16.8% | 6.3% | 8.8% |
| value_probe | 1.5% | 1.2% | 1.2% |
| partial_query | 17.5% | 20.6% | 23.7% |
| final_draft | 24.1% | 28.6% | 34.7% |
| error_recovery | 13.0% | 15.2% | 11.7% |
| submit | 27.2% | 28.1% | 19.8% |
| format_error | 0.0% | 0.0% | 0.0% |
