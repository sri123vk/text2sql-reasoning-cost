| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 51.5% |
| Mean / median steps per task | 4.34 / 4.0 |
| Mean prompt tokens per task | 6918 |
| Mean completion tokens per task | 123 |
| Prompt tokens that re-read earlier context | 74.5% |
| Prompt tokens served from prefix cache | 88.1% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 39.7% |
| Exploration steps re-deriving facts from earlier questions | 88.8% |
| ...as share of all steps | 37.4% |
| Repeated identical actions within a question | 90 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 37.9% | 10.0% | 15.5% |
| value_probe | 1.8% | 1.6% | 2.3% |
| partial_query | 12.3% | 18.6% | 20.1% |
| final_draft | 19.2% | 30.0% | 38.7% |
| error_recovery | 7.1% | 6.4% | 4.0% |
| submit | 21.7% | 33.3% | 19.3% |
| format_error | 0.0% | 0.0% | 0.0% |
