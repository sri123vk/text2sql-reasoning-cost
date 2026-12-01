| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 25.9% |
| Mean / median steps per task | 6.03 / 4.0 |
| Mean prompt tokens per task | 10575 |
| Mean completion tokens per task | 640 |
| Prompt tokens that re-read earlier context | 86.7% |
| Prompt tokens served from prefix cache | 91.9% |
| LLM share of (LLM + DB) time | 100.0% |
| Exploration share of steps (schema + value probes) | 23.5% |
| Exploration steps re-deriving facts from earlier questions | 83.8% |
| ...as share of all steps | 20.2% |
| Repeated identical actions within a question | 840 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 22.1% | 16.4% | 16.6% |
| value_probe | 1.3% | 1.1% | 1.2% |
| partial_query | 13.8% | 16.1% | 16.1% |
| final_draft | 11.8% | 13.5% | 13.6% |
| error_recovery | 36.4% | 40.3% | 40.0% |
| submit | 14.6% | 12.6% | 12.6% |
| format_error | 0.0% | 0.0% | 0.0% |
