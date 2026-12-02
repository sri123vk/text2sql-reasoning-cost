| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.0% |
| Mean / median steps per task | 4.43 / 3.0 |
| Mean prompt tokens per task | 7141 |
| Mean completion tokens per task | 467 |
| Prompt tokens that re-read earlier context | 82.6% |
| Prompt tokens served from prefix cache | 90.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 21.7% |
| Exploration steps re-deriving facts from earlier questions | 80.8% |
| ...as share of all steps | 18.2% |
| Repeated identical actions within a question | 349 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 19.7% | 15.4% | 20.5% |
| value_probe | 2.0% | 1.8% | 1.9% |
| partial_query | 17.5% | 20.2% | 21.1% |
| final_draft | 22.8% | 25.3% | 28.8% |
| error_recovery | 17.0% | 18.6% | 11.6% |
| submit | 20.9% | 18.6% | 16.0% |
| format_error | 0.1% | 0.1% | 0.1% |
