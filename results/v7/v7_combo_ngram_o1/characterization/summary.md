| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 49.8% |
| Mean / median steps per task | 3.69 / 3.0 |
| Mean prompt tokens per task | 4382 |
| Mean completion tokens per task | 289 |
| Prompt tokens that re-read earlier context | 73.5% |
| Prompt tokens served from prefix cache | 86.3% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 28.3% |
| Exploration steps re-deriving facts from earlier questions | 80.2% |
| ...as share of all steps | 22.7% |
| Repeated identical actions within a question | 68 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.5% | 16.8% | 20.6% |
| value_probe | 2.8% | 2.5% | 2.5% |
| partial_query | 16.4% | 20.2% | 22.3% |
| final_draft | 20.2% | 25.1% | 28.0% |
| error_recovery | 9.3% | 10.6% | 8.3% |
| submit | 25.8% | 24.9% | 18.3% |
| format_error | 0.0% | 0.0% | 0.0% |
