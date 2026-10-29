# BIRD data manifest

Source: original BIRD dev, https://bird-bench.oss-cn-beijing.aliyuncs.com/dev.zip
(md5 04b4af221c9186361f09b16abfd917ec, folder dev_20240627, 1534 questions, 11 databases).

Conversion: `prepare_bird.py --method stored_type` with duckdb 2.0.0. Per-column types come from
SQLite's typeof(): integer-only -> BIGINT, numeric -> DOUBLE, any text or a DATE/TIME declaration -> VARCHAR.
0 tables fell back to all-VARCHAR; 1 column differs from its declared type (european_football_2.Player.height,
declared INTEGER, holds reals -> DOUBLE). All 798 columns (43.6M values) verified equal to SQLite.

Parity (gold SQL on SQLite vs DuckDB): match_raw 1230, match_transpiled 196, target_error 84, mismatch 22, sqlite_error 2; 1426/1534 usable. Excluded list with reasons: `excluded.json`.

Subset: `make_subset.py --n 400 --seed 0 --design-frac 0.25` -> 398 questions (98 design, 300 heldout).

| file | md5 |
|---|---|
| tasks.json | 00cac560118498ad170e43e7a96d7afa |
| parity.json | 800cf6c1ba27760cdcbc3dbc6bdcdbf1 |
| subset.json | f67b6d795be6863ac0b814b565e3aa68 |
