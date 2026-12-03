| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 46.9% |
| Mean / median steps per task | 4.88 / 5.0 |
| Mean prompt tokens per task | 6953 |
| Mean completion tokens per task | 128 |
| Prompt tokens that re-read earlier context | 75.7% |
| Prompt tokens served from prefix cache | 85.1% |
| LLM share of (LLM + DB) time | 99.5% |
| Exploration share of steps (schema + value probes) | 41.4% |
| Exploration steps re-deriving facts from earlier questions | 65.7% |
| ...as share of all steps | 29.7% |
| Repeated identical actions within a question | 29 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 40.0% | 11.2% | 17.7% |
| value_probe | 1.5% | 1.6% | 1.7% |
| partial_query | 14.0% | 21.3% | 22.6% |
| final_draft | 16.7% | 25.4% | 34.6% |
| error_recovery | 9.4% | 10.3% | 5.5% |
| submit | 18.4% | 30.3% | 17.9% |
| format_error | 0.0% | 0.0% | 0.0% |
