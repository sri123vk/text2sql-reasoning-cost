| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.7% |
| Mean / median steps per task | 3.65 / 3.0 |
| Mean prompt tokens per task | 4205 |
| Mean completion tokens per task | 293 |
| Prompt tokens that re-read earlier context | 72.4% |
| Prompt tokens served from prefix cache | 86.5% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 26.8% |
| Exploration steps re-deriving facts from earlier questions | 80.8% |
| ...as share of all steps | 22.2% |
| Repeated identical actions within a question | 61 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 24.8% | 15.6% | 19.8% |
| value_probe | 2.0% | 1.8% | 2.0% |
| partial_query | 15.6% | 18.7% | 20.4% |
| final_draft | 23.1% | 28.6% | 31.4% |
| error_recovery | 8.5% | 9.7% | 7.7% |
| submit | 25.9% | 25.6% | 18.7% |
| format_error | 0.0% | 0.0% | 0.0% |
