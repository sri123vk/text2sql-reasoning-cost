| Metric | Value |
|---|---|
| Tasks | 300 |
| Execution accuracy | 51.0% |
| Mean / median steps per task | 3.43 / 3.0 |
| Mean prompt tokens per task | 7956 |
| Mean completion tokens per task | 243 |
| Prompt tokens that re-read earlier context | 61.7% |
| Prompt tokens served from prefix cache | 94.0% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 20.2% |
| Exploration steps re-deriving facts from earlier questions | 68.4% |
| ...as share of all steps | 16.8% |
| Repeated identical actions within a question | 73 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 19.2% | 8.2% | 11.4% |
| value_probe | 1.0% | 1.0% | 1.3% |
| partial_query | 18.1% | 22.2% | 25.1% |
| final_draft | 22.9% | 27.8% | 33.4% |
| error_recovery | 12.6% | 16.6% | 11.6% |
| submit | 26.2% | 24.4% | 17.3% |
| format_error | 0.0% | 0.0% | 0.0% |
