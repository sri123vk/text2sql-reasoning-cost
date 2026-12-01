| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.2% |
| Mean / median steps per task | 3.72 / 3.0 |
| Mean prompt tokens per task | 4386 |
| Mean completion tokens per task | 289 |
| Prompt tokens that re-read earlier context | 72.9% |
| Prompt tokens served from prefix cache | 86.2% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 27.6% |
| Exploration steps re-deriving facts from earlier questions | 82.1% |
| ...as share of all steps | 22.9% |
| Repeated identical actions within a question | 59 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.7% | 16.8% | 17.2% |
| value_probe | 2.0% | 1.9% | 2.0% |
| partial_query | 16.7% | 19.2% | 19.2% |
| final_draft | 22.4% | 28.0% | 27.8% |
| error_recovery | 7.6% | 8.6% | 8.6% |
| submit | 25.7% | 25.4% | 25.2% |
| format_error | 0.0% | 0.0% | 0.0% |
