| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.8% |
| Mean / median steps per task | 3.18 / 2.0 |
| Mean prompt tokens per task | 4771 |
| Mean completion tokens per task | 187 |
| Prompt tokens that re-read earlier context | 66.0% |
| Prompt tokens served from prefix cache | 91.4% |
| LLM share of (LLM + DB) time | 99.5% |
| Exploration share of steps (schema + value probes) | 18.3% |
| Exploration steps re-deriving facts from earlier questions | 72.4% |
| ...as share of all steps | 15.3% |
| Repeated identical actions within a question | 60 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.0% | 14.1% | 14.6% |
| value_probe | 1.3% | 1.4% | 1.4% |
| partial_query | 14.7% | 23.3% | 23.1% |
| final_draft | 26.5% | 43.0% | 46.7% |
| error_recovery | 9.9% | 13.6% | 9.8% |
| submit | 30.6% | 4.6% | 4.3% |
| format_error | 0.0% | 0.0% | 0.0% |
