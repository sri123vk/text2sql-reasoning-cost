| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 51.7% |
| Mean / median steps per task | 4.38 / 4.0 |
| Mean prompt tokens per task | 6941 |
| Mean completion tokens per task | 123 |
| Prompt tokens that re-read earlier context | 74.1% |
| Prompt tokens served from prefix cache | 87.8% |
| LLM share of (LLM + DB) time | 99.5% |
| Exploration share of steps (schema + value probes) | 40.4% |
| Exploration steps re-deriving facts from earlier questions | 89.2% |
| ...as share of all steps | 38.1% |
| Repeated identical actions within a question | 91 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 38.5% | 10.3% | 15.9% |
| value_probe | 1.9% | 1.9% | 2.4% |
| partial_query | 12.2% | 18.6% | 20.0% |
| final_draft | 18.9% | 30.6% | 39.5% |
| error_recovery | 7.0% | 5.7% | 3.5% |
| submit | 21.5% | 32.9% | 18.7% |
| format_error | 0.0% | 0.0% | 0.0% |
