| Metric | Value |
|---|---|
| Tasks | 60 |
| Execution accuracy | 40.0% |
| Mean / median steps per task | 4.02 / 4.0 |
| Mean prompt tokens per task | 9445 |
| Mean completion tokens per task | 108 |
| Prompt tokens that re-read earlier context | 73.1% |
| Prompt tokens served from prefix cache | 87.5% |
| LLM share of (LLM + DB) time | 99.4% |
| Exploration share of steps (schema + value probes) | 36.1% |
| Exploration steps re-deriving facts from earlier questions | 83.0% |
| ...as share of all steps | 32.4% |
| Repeated identical actions within a question | 26 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 32.4% | 8.6% | 14.0% |
| value_probe | 3.7% | 3.9% | 5.5% |
| partial_query | 10.4% | 18.2% | 20.5% |
| final_draft | 20.3% | 28.5% | 38.2% |
| error_recovery | 11.6% | 10.5% | 5.5% |
| submit | 21.6% | 30.3% | 16.2% |
| format_error | 0.0% | 0.0% | 0.0% |
