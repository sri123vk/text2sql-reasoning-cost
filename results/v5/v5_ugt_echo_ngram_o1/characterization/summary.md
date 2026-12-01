| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 48.5% |
| Mean / median steps per task | 3.52 / 3.0 |
| Mean prompt tokens per task | 18404 |
| Mean completion tokens per task | 383 |
| Prompt tokens that re-read earlier context | 64.4% |
| Prompt tokens served from prefix cache | 96.7% |
| LLM share of (LLM + DB) time | 99.9% |
| Exploration share of steps (schema + value probes) | 23.6% |
| Exploration steps re-deriving facts from earlier questions | 79.9% |
| ...as share of all steps | 21.6% |
| Repeated identical actions within a question | 194 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 22.2% | 25.0% | 21.1% |
| value_probe | 1.4% | 1.4% | 1.8% |
| partial_query | 14.1% | 15.1% | 18.6% |
| final_draft | 21.3% | 18.8% | 22.9% |
| error_recovery | 17.6% | 24.0% | 19.9% |
| submit | 23.2% | 15.6% | 15.8% |
| format_error | 0.1% | 0.0% | 0.1% |
