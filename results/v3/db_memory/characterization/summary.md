| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.2% |
| Mean / median steps per task | 4.96 / 4.0 |
| Mean prompt tokens per task | 7183 |
| Mean completion tokens per task | 495 |
| Prompt tokens that re-read earlier context | 82.0% |
| Prompt tokens served from prefix cache | 84.4% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 34.0% |
| Exploration steps re-deriving facts from earlier questions | 86.2% |
| ...as share of all steps | 28.2% |
| Repeated identical actions within a question | 334 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 31.1% | 24.2% | 24.4% |
| value_probe | 2.9% | 2.7% | 2.7% |
| partial_query | 13.2% | 15.1% | 15.1% |
| final_draft | 18.2% | 21.1% | 21.0% |
| error_recovery | 15.1% | 17.5% | 17.5% |
| submit | 19.5% | 19.4% | 19.2% |
| format_error | 0.0% | 0.0% | 0.0% |
