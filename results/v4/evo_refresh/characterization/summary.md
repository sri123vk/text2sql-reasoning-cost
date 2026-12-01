| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 31.2% |
| Mean / median steps per task | 4.71 / 4.0 |
| Mean prompt tokens per task | 7369 |
| Mean completion tokens per task | 490 |
| Prompt tokens that re-read earlier context | 82.2% |
| Prompt tokens served from prefix cache | 89.4% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 27.9% |
| Exploration steps re-deriving facts from earlier questions | 82.1% |
| ...as share of all steps | 22.6% |
| Repeated identical actions within a question | 312 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.9% | 20.0% | 20.1% |
| value_probe | 2.0% | 1.7% | 1.8% |
| partial_query | 16.5% | 18.9% | 18.9% |
| final_draft | 19.1% | 22.5% | 22.4% |
| error_recovery | 16.2% | 18.4% | 18.4% |
| submit | 20.3% | 18.4% | 18.4% |
| format_error | 0.0% | 0.0% | 0.0% |
