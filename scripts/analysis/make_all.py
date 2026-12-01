#!/usr/bin/env python3
"""Regenerate every analysis output under results/analysis/ and REPORT.md.

  python scripts/analysis/make_all.py [--gpu-usd-per-hour 0.71] [--api-in 1.0] [--api-out 4.0]
                                      [--api-cached-factor 0.1] [--db-dir ../bird_duckdb/duckdb]

Steps: cost model (C6), Pareto frontier, reasoning elasticity, characterization (C1),
statistics (TOST / Holm-McNemar / cluster bootstrap / noise floor), evolving-database safety
(C4), report. All deterministic (fixed seeds).
"""
import argparse
import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import characterize_c1  # noqa: E402
import cost_model  # noqa: E402
import elasticity  # noqa: E402
import evo_safety  # noqa: E402
import pareto  # noqa: E402
import report  # noqa: E402
import stats  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    cost_model.add_args(p)
    p.add_argument("--db-dir", default=evo_safety.DEFAULT_DB_DIR)
    a = p.parse_args()
    price = ["--gpu-usd-per-hour", str(a.gpu_usd_per_hour), "--api-in", str(a.api_in), "--api-out", str(a.api_out),
             "--api-cached-factor", str(a.api_cached_factor)]
    cost_model.main(price)
    pareto.main(price)
    elasticity.main([])
    characterize_c1.main([])
    stats.main([])
    evo_safety.main(["--db-dir", a.db_dir])
    report.main()


if __name__ == "__main__":
    main()
