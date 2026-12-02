| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 53.3% |
| Mean / median steps per task | 3.08 / 2.0 |
| Mean prompt tokens per task | 4931 |
| Mean completion tokens per task | 191 |
| Prompt tokens that re-read earlier context | 64.3% |
| Prompt tokens served from prefix cache | 90.8% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 14.5% |
| Exploration steps re-deriving facts from earlier questions | 62.6% |
| ...as share of all steps | 11.4% |
| Repeated identical actions within a question | 76 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 12.7% | 10.1% | 10.6% |
| value_probe | 1.9% | 1.8% | 1.8% |
| partial_query | 15.2% | 23.4% | 23.5% |
| final_draft | 27.9% | 45.9% | 49.6% |
| error_recovery | 11.5% | 14.5% | 10.4% |
| submit | 30.9% | 4.3% | 4.1% |
| format_error | 0.0% | 0.0% | 0.0% |
