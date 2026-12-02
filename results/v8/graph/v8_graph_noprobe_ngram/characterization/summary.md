| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.8% |
| Mean / median steps per task | 3.02 / 2.0 |
| Mean prompt tokens per task | 4814 |
| Mean completion tokens per task | 190 |
| Prompt tokens that re-read earlier context | 63.7% |
| Prompt tokens served from prefix cache | 91.2% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 14.7% |
| Exploration steps re-deriving facts from earlier questions | 60.5% |
| ...as share of all steps | 9.8% |
| Repeated identical actions within a question | 54 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 12.5% | 10.4% | 10.6% |
| value_probe | 2.2% | 2.5% | 2.4% |
| partial_query | 15.0% | 23.6% | 23.5% |
| final_draft | 27.9% | 44.5% | 48.9% |
| error_recovery | 10.6% | 13.9% | 9.8% |
| submit | 31.9% | 5.1% | 4.9% |
| format_error | 0.0% | 0.0% | 0.0% |
