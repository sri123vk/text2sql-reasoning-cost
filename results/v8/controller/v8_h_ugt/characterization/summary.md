| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 54.7% |
| Mean / median steps per task | 3.38 / 3.0 |
| Mean prompt tokens per task | 8126 |
| Mean completion tokens per task | 243 |
| Prompt tokens that re-read earlier context | 62.2% |
| Prompt tokens served from prefix cache | 94.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 21.4% |
| Exploration steps re-deriving facts from earlier questions | 69.6% |
| ...as share of all steps | 16.5% |
| Repeated identical actions within a question | 46 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 19.9% | 7.9% | 11.1% |
| value_probe | 1.5% | 1.2% | 1.5% |
| partial_query | 15.4% | 18.1% | 21.2% |
| final_draft | 23.4% | 28.8% | 34.7% |
| error_recovery | 11.3% | 13.0% | 10.0% |
| submit | 28.5% | 31.0% | 21.5% |
| format_error | 0.0% | 0.0% | 0.0% |
