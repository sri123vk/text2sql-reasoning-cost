| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 48.0% |
| Mean / median steps per task | 4.18 / 4.0 |
| Mean prompt tokens per task | 5780 |
| Mean completion tokens per task | 180 |
| Prompt tokens that re-read earlier context | 73.5% |
| Prompt tokens served from prefix cache | 83.4% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 28.8% |
| Exploration steps re-deriving facts from earlier questions | 48.0% |
| ...as share of all steps | 17.3% |
| Repeated identical actions within a question | 53 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 27.1% | 13.7% | 19.1% |
| value_probe | 1.7% | 1.8% | 2.3% |
| partial_query | 18.0% | 23.6% | 24.8% |
| final_draft | 20.2% | 33.0% | 38.3% |
| error_recovery | 12.2% | 5.7% | 4.0% |
| submit | 20.7% | 22.2% | 11.5% |
| format_error | 0.0% | 0.0% | 0.0% |
