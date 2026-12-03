| Metric | Value |
|---|---|
| Tasks | 400 |
| Execution accuracy | 50.7% |
| Mean / median steps per task | 3.22 / 2.0 |
| Mean prompt tokens per task | 4946 |
| Mean completion tokens per task | 197 |
| Prompt tokens that re-read earlier context | 66.6% |
| Prompt tokens served from prefix cache | 91.3% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 17.7% |
| Exploration steps re-deriving facts from earlier questions | 71.5% |
| ...as share of all steps | 14.6% |
| Repeated identical actions within a question | 62 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 16.3% | 12.3% | 13.2% |
| value_probe | 1.4% | 1.6% | 1.7% |
| partial_query | 15.2% | 24.3% | 24.5% |
| final_draft | 25.6% | 40.6% | 44.4% |
| error_recovery | 11.8% | 16.5% | 12.0% |
| submit | 29.7% | 4.7% | 4.2% |
| format_error | 0.0% | 0.0% | 0.0% |
