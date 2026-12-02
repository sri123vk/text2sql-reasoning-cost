| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 50.5% |
| Mean / median steps per task | 3.32 / 3.0 |
| Mean prompt tokens per task | 4548 |
| Mean completion tokens per task | 212 |
| Prompt tokens that re-read earlier context | 67.4% |
| Prompt tokens served from prefix cache | 89.4% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 22.0% |
| Exploration steps re-deriving facts from earlier questions | 74.1% |
| ...as share of all steps | 17.1% |
| Repeated identical actions within a question | 64 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 19.7% | 16.1% | 17.1% |
| value_probe | 2.3% | 2.4% | 2.4% |
| partial_query | 14.4% | 22.8% | 24.5% |
| final_draft | 23.5% | 34.5% | 38.3% |
| error_recovery | 11.9% | 19.0% | 12.8% |
| submit | 28.2% | 5.2% | 4.9% |
| format_error | 0.0% | 0.0% | 0.0% |
