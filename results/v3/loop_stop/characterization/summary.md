| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 41.7% |
| Mean / median steps per task | 5.77 / 5.0 |
| Mean prompt tokens per task | 6031 |
| Mean completion tokens per task | 491 |
| Prompt tokens that re-read earlier context | 79.4% |
| Prompt tokens served from prefix cache | 82.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 47.8% |
| Exploration steps re-deriving facts from earlier questions | 91.3% |
| ...as share of all steps | 45.2% |
| Repeated identical actions within a question | 174 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 45.9% | 35.7% | 35.8% |
| value_probe | 1.9% | 1.9% | 2.0% |
| partial_query | 13.2% | 17.6% | 17.6% |
| final_draft | 12.2% | 15.5% | 15.6% |
| error_recovery | 11.5% | 12.7% | 12.6% |
| submit | 15.3% | 16.6% | 16.4% |
| format_error | 0.0% | 0.0% | 0.0% |
