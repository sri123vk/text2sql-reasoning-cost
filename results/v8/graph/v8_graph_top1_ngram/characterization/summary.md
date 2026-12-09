| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.5% |
| Mean / median steps per task | 3.10 / 2.0 |
| Mean prompt tokens per task | 5019 |
| Mean completion tokens per task | 193 |
| Prompt tokens that re-read earlier context | 65.2% |
| Prompt tokens served from prefix cache | 91.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 17.6% |
| Exploration steps re-deriving facts from earlier questions | 65.1% |
| ...as share of all steps | 11.4% |
| Repeated identical actions within a question | 38 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 14.8% | 12.1% | 12.6% |
| value_probe | 2.8% | 2.9% | 2.4% |
| partial_query | 14.1% | 22.5% | 23.6% |
| final_draft | 26.7% | 43.3% | 47.0% |
| error_recovery | 10.1% | 14.3% | 9.9% |
| submit | 31.5% | 4.7% | 4.4% |
| format_error | 0.0% | 0.0% | 0.0% |
