| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 52.3% |
| Mean / median steps per task | 3.12 / 2.0 |
| Mean prompt tokens per task | 7235 |
| Mean completion tokens per task | 222 |
| Prompt tokens that re-read earlier context | 60.0% |
| Prompt tokens served from prefix cache | 94.1% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 20.9% |
| Exploration steps re-deriving facts from earlier questions | 66.4% |
| ...as share of all steps | 16.0% |
| Repeated identical actions within a question | 58 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 19.5% | 8.1% | 10.5% |
| value_probe | 1.4% | 1.3% | 1.7% |
| partial_query | 16.4% | 18.6% | 22.2% |
| final_draft | 24.9% | 30.8% | 36.4% |
| error_recovery | 13.4% | 15.7% | 11.6% |
| submit | 24.3% | 25.6% | 17.5% |
| format_error | 0.0% | 0.0% | 0.0% |
