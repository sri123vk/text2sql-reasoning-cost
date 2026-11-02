| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 32.9% |
| Mean / median steps per task | 5.14 / 4.0 |
| Mean prompt tokens per task | 7694 |
| Mean completion tokens per task | 531 |
| Prompt tokens that re-read earlier context | 82.9% |
| Prompt tokens served from prefix cache | 85.1% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 37.8% |
| Exploration steps re-deriving facts from earlier questions | 87.9% |
| ...as share of all steps | 32.0% |
| Repeated identical actions within a question | 293 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 35.5% | 25.2% | 25.5% |
| value_probe | 2.2% | 1.9% | 1.9% |
| partial_query | 13.5% | 15.5% | 15.4% |
| final_draft | 17.0% | 19.5% | 19.5% |
| error_recovery | 13.1% | 21.4% | 21.3% |
| submit | 18.6% | 16.5% | 16.4% |
| format_error | 0.0% | 0.0% | 0.0% |
