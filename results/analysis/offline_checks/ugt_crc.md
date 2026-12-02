design probes: 98 questions, 331 probes.

| action | probes | gated@deployed | disagree | CP95 upper (sel.) | LTT tau a=0.02 | LTT tau a=0.05 | LTT tau a=0.1 | CRC tau a=0.02 | CRC tau a=0.05 | CRC tau a=0.1 | CRC bound @deployed |
|---|---|---|---|---|---|---|---|---|---|---|---|
| list_tables | 36 | 7 | 0 | 0.348 | 1.01 | 1.01 | 1.01 | 0.7 | 0.55 | 0.5 | 0.0101 |
| describe_table | 98 | 31 | 1 | 0.144 | 1.01 | 1.01 | 1.01 | 0.85 | 0.7 | 0.6 | 0.0121 |
| run_sql | 72 | 28 | 1 | 0.159 | 1.01 | 1.01 | 1.01 | 0.65 | 0.5 | 0.5 | 0.0118 |
| submit | 125 | 0 | 0 | - | 1.01 | 1.01 | 1.01 | 0.995 | 0.95 | 0.55 | 0.0101 |
| pooled_non_submit | 206 | 66 | 2 | 0.092 | 1.01 | 1.01 | 1.01 | 0.85 | 0.8 | 0.65 | 0.0138 |
| explore(list+describe) | 134 | 38 | 1 | 0.119 | 1.01 | 1.01 | 1.01 | 0.85 | 0.75 | 0.6 | 0.0121 |

CRC with the loss normalized by the question's probes of that action only: list_tables: a=0.02: 0.75, a=0.05: 0.6, a=0.1: 0.55; describe_table: a=0.02: 0.85, a=0.05: 0.8, a=0.1: 0.7; run_sql: a=0.02: 0.85, a=0.05: 0.55, a=0.1: 0.5; submit: a=0.02: 1.01, a=0.05: 0.99, a=0.1: 0.95; pooled_non_submit: a=0.02: 0.85, a=0.05: 0.8, a=0.1: 0.75; explore(list+describe): a=0.02: 0.85, a=0.05: 0.8, a=0.1: 0.7

Fixed-sequence LTT that passes over grid points with no gated probe (delta = 0.05): list_tables: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; describe_table: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; run_sql: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; submit: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; pooled_non_submit: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; explore(list+describe): a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01

LTT with Bonferroni over the 13-point grid (delta = 0.05): list_tables: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; describe_table: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; run_sql: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; submit: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; pooled_non_submit: a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01; explore(list+describe): a=0.02: 1.01, a=0.05: 1.01, a=0.1: 1.01

Gated probes needed to certify R_sel <= alpha at delta = 0.05 at the observed disagreement rate: list_tables: a=0.02: 149, a=0.05: 59, a=0.1: 29; describe_table: a=0.02: None, a=0.05: 336, a=0.1: 29; run_sql: a=0.02: None, a=0.05: 530, a=0.1: 46; pooled_non_submit: a=0.02: None, a=0.05: 260, a=0.1: 29; explore(list+describe): a=0.02: None, a=0.05: 181, a=0.1: 29

LTT: delta = 0.05, fixed sequence high -> low; 1.01 = never gate. CRC bound = n/(n+1) * mean loss + 1/(n+1).
