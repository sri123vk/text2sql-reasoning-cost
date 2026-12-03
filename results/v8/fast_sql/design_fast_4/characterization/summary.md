| Metric | Value |
|---|---|
| Tasks | 38 |
| Execution accuracy | 52.6% |
| Mean / median steps per task | 4.92 / 4.0 |
| Mean prompt tokens per task | 8030 |
| Mean completion tokens per task | 128 |
| Prompt tokens that re-read earlier context | 75.1% |
| Prompt tokens served from prefix cache | 82.3% |
| LLM share of (LLM + DB) time | 99.4% |
| Exploration share of steps (schema + value probes) | 41.2% |
| Exploration steps re-deriving facts from earlier questions | 47.7% |
| ...as share of all steps | 21.9% |
| Repeated identical actions within a question | 16 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 38.5% | 11.0% | 19.9% |
| value_probe | 2.7% | 3.1% | 2.6% |
| partial_query | 12.8% | 20.1% | 23.7% |
| final_draft | 16.6% | 27.2% | 34.1% |
| error_recovery | 11.2% | 10.2% | 5.0% |
| submit | 18.2% | 28.4% | 14.7% |
| format_error | 0.0% | 0.0% | 0.0% |
