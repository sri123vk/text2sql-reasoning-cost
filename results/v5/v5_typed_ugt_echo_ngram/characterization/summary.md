| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 33.7% |
| Mean / median steps per task | 3.62 / 4.0 |
| Mean prompt tokens per task | 15677 |
| Mean completion tokens per task | 592 |
| Prompt tokens that re-read earlier context | 62.9% |
| Prompt tokens served from prefix cache | 96.7% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 24.5% |
| Exploration steps re-deriving facts from earlier questions | 79.4% |
| ...as share of all steps | 18.7% |
| Repeated identical actions within a question | 272 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 23.6% | 33.2% | 32.7% |
| value_probe | 0.8% | 0.8% | 0.8% |
| partial_query | 14.8% | 14.9% | 17.3% |
| final_draft | 12.3% | 7.5% | 11.5% |
| error_recovery | 29.1% | 33.3% | 27.4% |
| submit | 19.3% | 10.3% | 10.4% |
| format_error | 0.0% | 0.0% | 0.0% |
