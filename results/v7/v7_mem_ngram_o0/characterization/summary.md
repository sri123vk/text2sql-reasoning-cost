| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 51.7% |
| Mean / median steps per task | 3.26 / 3.0 |
| Mean prompt tokens per task | 4918 |
| Mean completion tokens per task | 202 |
| Prompt tokens that re-read earlier context | 66.4% |
| Prompt tokens served from prefix cache | 91.4% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 18.0% |
| Exploration steps re-deriving facts from earlier questions | 70.9% |
| ...as share of all steps | 14.2% |
| Repeated identical actions within a question | 70 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 16.2% | 12.6% | 13.4% |
| value_probe | 1.8% | 2.2% | 2.2% |
| partial_query | 15.2% | 23.3% | 25.7% |
| final_draft | 24.1% | 36.7% | 39.9% |
| error_recovery | 14.2% | 21.4% | 14.9% |
| submit | 28.6% | 3.9% | 3.9% |
| format_error | 0.0% | 0.0% | 0.0% |
