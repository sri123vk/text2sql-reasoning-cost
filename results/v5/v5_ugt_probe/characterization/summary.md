| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 50.0% |
| Mean / median steps per task | 3.87 / 3.0 |
| Mean prompt tokens per task | 9305 |
| Mean completion tokens per task | 298 |
| Prompt tokens that re-read earlier context | 64.6% |
| Prompt tokens served from prefix cache | 92.3% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 26.1% |
| Exploration steps re-deriving facts from earlier questions | 40.5% |
| ...as share of all steps | 11.9% |
| Repeated identical actions within a question | 27 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 24.8% | 15.3% | 19.6% |
| value_probe | 1.3% | 1.2% | 1.5% |
| partial_query | 16.6% | 19.6% | 22.7% |
| final_draft | 20.8% | 26.6% | 30.7% |
| error_recovery | 11.9% | 12.7% | 8.4% |
| submit | 24.5% | 24.6% | 17.1% |
| format_error | 0.0% | 0.0% | 0.0% |
