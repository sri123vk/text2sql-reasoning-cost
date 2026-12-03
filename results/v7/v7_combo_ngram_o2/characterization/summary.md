| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 52.2% |
| Mean / median steps per task | 3.56 / 3.0 |
| Mean prompt tokens per task | 3990 |
| Mean completion tokens per task | 275 |
| Prompt tokens that re-read earlier context | 72.5% |
| Prompt tokens served from prefix cache | 86.4% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 25.6% |
| Exploration steps re-deriving facts from earlier questions | 79.1% |
| ...as share of all steps | 22.0% |
| Repeated identical actions within a question | 67 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 23.9% | 15.2% | 19.1% |
| value_probe | 1.8% | 1.8% | 2.0% |
| partial_query | 16.8% | 20.6% | 22.0% |
| final_draft | 20.9% | 25.5% | 29.7% |
| error_recovery | 9.8% | 10.5% | 8.4% |
| submit | 26.9% | 26.4% | 18.8% |
| format_error | 0.0% | 0.0% | 0.0% |
