| Metric | Value |
|---|---|
| Tasks | 398 |
| Execution accuracy | 44.2% |
| Mean / median steps per task | 4.74 / 3.0 |
| Mean prompt tokens per task | 10738 |
| Mean completion tokens per task | 370 |
| Prompt tokens that re-read earlier context | 82.3% |
| Prompt tokens served from prefix cache | 83.9% |
| LLM share of (LLM + DB) time | 99.8% |
| Exploration share of steps (schema + value probes) | 18.8% |
| Exploration steps re-deriving facts from earlier questions | 70.2% |
| ...as share of all steps | 13.5% |
| Repeated identical actions within a question | 640 |

| Role | Steps | Completion tokens | LLM time |
|---|---|---|---|
| schema_lookup | 16.4% | 7.5% | 9.4% |
| value_probe | 2.4% | 1.8% | 2.4% |
| partial_query | 14.4% | 16.0% | 22.8% |
| final_draft | 18.4% | 20.3% | 25.8% |
| error_recovery | 27.9% | 32.1% | 20.4% |
| submit | 20.5% | 22.1% | 19.0% |
| format_error | 0.1% | 0.1% | 0.3% |
