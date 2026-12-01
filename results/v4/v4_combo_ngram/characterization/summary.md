| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.0% |
| Mean / median steps per task | 3.68 / 3.0 |
| Mean prompt tokens per task | 4244 |
| Mean completion tokens per task | 288 |
| Prompt tokens that re-read earlier context | 72.4% |
| Prompt tokens served from prefix cache | 86.2% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 27.1% |
| Exploration steps re-deriving facts from earlier questions | 80.5% |
| ...as share of all steps | 22.1% |
| Repeated identical actions within a question | 74 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.0% | 16.1% | 20.5% |
| value_probe | 2.1% | 2.0% | 2.2% |
| partial_query | 15.6% | 18.2% | 20.0% |
| final_draft | 22.9% | 28.5% | 31.8% |
| error_recovery | 8.6% | 10.0% | 7.2% |
| submit | 25.8% | 25.2% | 18.3% |
| format_error | 0.0% | 0.0% | 0.0% |
