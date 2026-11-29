# `hypothesis_testing/h2` — H2 Temporal Burstiness Pipeline
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Runs Steps 4–8 for `H2` (`log1p_tx_lifetime_days` primary, `burst_ratio_usdt`
descriptive, `h2_pass_ge5` & `h2_pass_any_usdt` binary conjunction contrasts,
activity-band stratification, and seed-cluster bootstrap) over frozen Parquet.

```bash
python -m unittest src.scripts.hypothesis_testing.h2.tests.test_h2
python -m src.scripts.hypothesis_testing.h2.main
```
