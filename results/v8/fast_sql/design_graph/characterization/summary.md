| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 44.9% |
| Mean / median steps per task | 4.97 / 4.0 |
| Mean prompt tokens per task | 7908 |
| Mean completion tokens per task | 137 |
| Prompt tokens that re-read earlier context | 77.7% |
| Prompt tokens served from prefix cache | 86.2% |
| LLM share of (LLM + DB) time | 99.7% |
| Exploration share of steps (schema + value probes) | 39.6% |
| Exploration steps re-deriving facts from earlier questions | 65.1% |
| ...as share of all steps | 27.9% |
| Repeated identical actions within a question | 24 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 37.8% | 10.1% | 16.7% |
| value_probe | 1.8% | 2.0% | 2.1% |
| partial_query | 15.6% | 25.7% | 25.9% |
| final_draft | 16.2% | 24.2% | 32.6% |
| error_recovery | 10.1% | 10.1% | 5.5% |
| submit | 18.5% | 27.9% | 17.1% |
| format_error | 0.0% | 0.0% | 0.0% |
