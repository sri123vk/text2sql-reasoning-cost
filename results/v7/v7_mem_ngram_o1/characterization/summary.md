| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 51.2% |
| Mean / median steps per task | 3.17 / 2.0 |
| Mean prompt tokens per task | 4509 |
| Mean completion tokens per task | 187 |
| Prompt tokens that re-read earlier context | 65.6% |
| Prompt tokens served from prefix cache | 91.4% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 18.7% |
| Exploration steps re-deriving facts from earlier questions | 72.9% |
| ...as share of all steps | 15.1% |
| Repeated identical actions within a question | 55 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 17.3% | 14.3% | 14.7% |
| value_probe | 1.4% | 1.6% | 1.6% |
| partial_query | 14.7% | 23.5% | 24.2% |
| final_draft | 26.1% | 41.7% | 44.9% |
| error_recovery | 10.2% | 14.4% | 10.0% |
| submit | 30.3% | 4.5% | 4.6% |
| format_error | 0.0% | 0.0% | 0.0% |
