| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 45.0% |
| Mean / median steps per task | 4.04 / 4.0 |
| Mean prompt tokens per task | 6217 |
| Mean completion tokens per task | 118 |
| Prompt tokens that re-read earlier context | 75.5% |
| Prompt tokens served from prefix cache | 87.2% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 36.0% |
| Exploration steps re-deriving facts from earlier questions | 82.5% |
| ...as share of all steps | 33.1% |
| Repeated identical actions within a question | 89 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 33.4% | 8.7% | 12.6% |
| value_probe | 2.6% | 2.4% | 3.0% |
| partial_query | 12.4% | 18.1% | 17.5% |
| final_draft | 16.5% | 23.7% | 29.5% |
| error_recovery | 10.1% | 7.4% | 5.4% |
| submit | 25.1% | 39.7% | 32.1% |
| format_error | 0.0% | 0.0% | 0.0% |
