### heldout (n = 300)

| configuration | accuracy | output tok/q | LLM s/q | API $/1k q |
|---|---|---|---|---|
| v5_nothink_mem_ngram | 50.0% | 122 | 6.30 | 1.918 |
| v5_ugt_ngram | 55.3% | 239 | 11.50 | 2.205 |
| v5_mem_ngram | 51.0% | 200 | 10.07 | 1.648 |
| v5_combo_ngram | 50.0% | 296 | 13.23 | 2.112 |
| v5_baseline | 42.3% | 584 | 37.94 | 4.401 |
| ORACLE (any correct, cheapest correct) | 72.3% | 134 | 7.16 | 1.354 |

Solved by none: 83; by all five: 73; by exactly one: {'v5_nothink_mem_ngram': 11, 'v5_baseline': 6, 'v5_mem_ngram': 3, 'v5_combo_ngram': 7, 'v5_ugt_ngram': 8}

Noise floor, v5_baseline x3 orders (n = 300): mean single-run accuracy 43.6%, any-correct 49.7%
Noise floor, v5_combo_ngram x2 orders (n = 300): mean single-run accuracy 50.0%, any-correct 59.7%
Noise floor, v5_ugt_echo_ngram x3 orders (n = 300): mean single-run accuracy 44.6%, any-correct 67.3%

### all (n = 398)

| configuration | accuracy | output tok/q | LLM s/q | API $/1k q |
|---|---|---|---|---|
| v5_nothink_mem_ngram | 49.7% | 123 | 6.35 | 1.950 |
| v5_ugt_ngram | 54.5% | 243 | 11.54 | 2.263 |
| v5_mem_ngram | 50.0% | 197 | 9.90 | 1.641 |
| v5_combo_ngram | 48.7% | 302 | 13.34 | 2.207 |
| v5_baseline | 42.0% | 597 | 38.71 | 4.435 |
| ORACLE (any correct, cheapest correct) | 69.8% | 132 | 7.15 | 1.333 |

Solved by none: 120; by all five: 96; by exactly one: {'v5_nothink_mem_ngram': 13, 'v5_baseline': 7, 'v5_mem_ngram': 3, 'v5_ugt_ngram': 9, 'v5_combo_ngram': 7}

Noise floor, v5_baseline x3 orders (n = 398): mean single-run accuracy 43.5%, any-correct 49.2%
Noise floor, v5_combo_ngram x2 orders (n = 398): mean single-run accuracy 49.0%, any-correct 58.5%
Noise floor, v5_ugt_echo_ngram x3 orders (n = 398): mean single-run accuracy 43.6%, any-correct 66.6%

### Realistic routers (design -> heldout)

| router | accuracy | output tok/q | LLM s/q |
|---|---|---|---|
| by_difficulty | 54.3% | 198 | 9.75 |
| by_db | 50.3% | 183 | 8.94 |
| by_db_difficulty | 53.7% | 206 | 10.96 |
