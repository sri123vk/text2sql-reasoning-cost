| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 48.3% |
| Mean / median steps per task | 4.42 / 4.0 |
| Mean prompt tokens per task | 6768 |
| Mean completion tokens per task | 119 |
| Prompt tokens that re-read earlier context | 74.2% |
| Prompt tokens served from prefix cache | 87.7% |
| LLM share of (LLM + DB) time | 99.6% |
| Exploration share of steps (schema + value probes) | 40.5% |
| Exploration steps re-deriving facts from earlier questions | 84.7% |
| ...as share of all steps | 36.8% |
| Repeated identical actions within a question | 78 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 38.8% | 10.5% | 16.3% |
| value_probe | 1.7% | 1.8% | 2.5% |
| partial_query | 11.0% | 15.7% | 18.0% |
| final_draft | 19.8% | 31.7% | 40.6% |
| error_recovery | 7.8% | 7.2% | 4.4% |
| submit | 21.0% | 33.1% | 18.1% |
| format_error | 0.0% | 0.0% | 0.0% |
