| Metric | Value |
|---|---|
| Tasks | 98 |
| Execution accuracy | 46.9% |
| Mean / median steps per task | 4.00 / 4.0 |
| Mean prompt tokens per task | 5287 |
| Mean completion tokens per task | 182 |
| Prompt tokens that re-read earlier context | 72.6% |
| Prompt tokens served from prefix cache | 83.4% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 26.3% |
| Exploration steps re-deriving facts from earlier questions | 45.1% |
| ...as share of all steps | 15.3% |
| Repeated identical actions within a question | 40 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.0% | 13.2% | 18.3% |
| value_probe | 1.3% | 1.6% | 1.9% |
| partial_query | 18.6% | 24.7% | 25.0% |
| final_draft | 21.4% | 33.5% | 39.6% |
| error_recovery | 11.2% | 5.1% | 3.7% |
| submit | 22.4% | 21.9% | 11.4% |
| format_error | 0.0% | 0.0% | 0.0% |
