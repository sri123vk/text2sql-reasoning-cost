| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 30.7% |
| Mean / median steps per task | 5.19 / 4.0 |
| Mean prompt tokens per task | 10646 |
| Mean completion tokens per task | 556 |
| Prompt tokens that re-read earlier context | 83.3% |
| Prompt tokens served from prefix cache | 92.1% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 26.5% |
| Exploration steps re-deriving facts from earlier questions | 82.2% |
| ...as share of all steps | 21.9% |
| Repeated identical actions within a question | 546 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 25.0% | 19.5% | 19.6% |
| value_probe | 1.5% | 1.3% | 1.4% |
| partial_query | 15.2% | 17.9% | 18.0% |
| final_draft | 20.0% | 21.2% | 21.3% |
| error_recovery | 20.5% | 24.3% | 24.1% |
| submit | 17.3% | 15.5% | 15.5% |
| format_error | 0.5% | 0.2% | 0.2% |
