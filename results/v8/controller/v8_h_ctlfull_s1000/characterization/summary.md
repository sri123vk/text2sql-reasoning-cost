| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 51.3% |
| Mean / median steps per task | 3.63 / 3.0 |
| Mean prompt tokens per task | 5448 |
| Mean completion tokens per task | 179 |
| Prompt tokens that re-read earlier context | 71.5% |
| Prompt tokens served from prefix cache | 86.8% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 21.4% |
| Exploration steps re-deriving facts from earlier questions | 73.4% |
| ...as share of all steps | 20.7% |
| Repeated identical actions within a question | 84 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 20.0% | 9.4% | 13.2% |
| value_probe | 1.4% | 1.1% | 1.4% |
| partial_query | 17.7% | 22.2% | 24.5% |
| final_draft | 23.5% | 37.2% | 45.0% |
| error_recovery | 12.2% | 6.9% | 5.0% |
| submit | 25.2% | 23.2% | 11.0% |
| format_error | 0.0% | 0.0% | 0.0% |
