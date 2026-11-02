| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.0% |
| Mean / median steps per task | 3.68 / 3.0 |
| Mean prompt tokens per task | 4186 |
| Mean completion tokens per task | 285 |
| Prompt tokens that re-read earlier context | 72.6% |
| Prompt tokens served from prefix cache | 86.4% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 27.8% |
| Exploration steps re-deriving facts from earlier questions | 81.5% |
| ...as share of all steps | 22.8% |
| Repeated identical actions within a question | 79 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.6% | 16.3% | 16.6% |
| value_probe | 2.2% | 2.0% | 2.0% |
| partial_query | 15.7% | 18.7% | 18.7% |
| final_draft | 21.5% | 26.6% | 26.4% |
| error_recovery | 9.8% | 11.6% | 11.5% |
| submit | 25.3% | 24.8% | 24.8% |
| format_error | 0.0% | 0.0% | 0.0% |
