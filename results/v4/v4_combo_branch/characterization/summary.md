| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.0% |
| Mean / median steps per task | 3.73 / 3.0 |
| Mean prompt tokens per task | 4404 |
| Mean completion tokens per task | 368 |
| Prompt tokens that re-read earlier context | 73.7% |
| Prompt tokens served from prefix cache | 86.8% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 28.5% |
| Exploration steps re-deriving facts from earlier questions | 82.3% |
| ...as share of all steps | 24.1% |
| Repeated identical actions within a question | 63 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 26.6% | 14.0% | 17.7% |
| value_probe | 1.9% | 1.4% | 1.8% |
| partial_query | 16.7% | 15.7% | 19.4% |
| final_draft | 21.6% | 21.4% | 26.3% |
| error_recovery | 7.6% | 27.0% | 10.1% |
| submit | 25.6% | 20.5% | 24.7% |
| format_error | 0.0% | 0.0% | 0.0% |
