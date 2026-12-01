| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 52.5% |
| Mean / median steps per task | 3.37 / 3.0 |
| Mean prompt tokens per task | 3485 |
| Mean completion tokens per task | 264 |
| Prompt tokens that re-read earlier context | 71.2% |
| Prompt tokens served from prefix cache | 87.0% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 20.0% |
| Exploration steps re-deriving facts from earlier questions | 74.2% |
| ...as share of all steps | 16.3% |
| Repeated identical actions within a question | 44 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 18.6% | 11.5% | 11.8% |
| value_probe | 1.5% | 1.4% | 1.4% |
| partial_query | 17.4% | 20.1% | 20.0% |
| final_draft | 24.0% | 28.4% | 28.3% |
| error_recovery | 10.1% | 10.9% | 10.8% |
| submit | 28.4% | 27.8% | 27.7% |
| format_error | 0.0% | 0.0% | 0.0% |
