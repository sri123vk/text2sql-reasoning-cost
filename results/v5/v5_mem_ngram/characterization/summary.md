| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 50.0% |
| Mean / median steps per task | 3.24 / 3.0 |
| Mean prompt tokens per task | 4788 |
| Mean completion tokens per task | 197 |
| Prompt tokens that re-read earlier context | 66.1% |
| Prompt tokens served from prefix cache | 91.3% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 19.8% |
| Exploration steps re-deriving facts from earlier questions | 72.7% |
| ...as share of all steps | 15.3% |
| Repeated identical actions within a question | 48 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 18.1% | 14.9% | 15.6% |
| value_probe | 1.7% | 2.0% | 1.9% |
| partial_query | 14.7% | 22.8% | 24.3% |
| final_draft | 24.3% | 37.6% | 41.0% |
| error_recovery | 11.9% | 17.2% | 12.2% |
| submit | 29.4% | 5.5% | 5.0% |
| format_error | 0.0% | 0.0% | 0.0% |
