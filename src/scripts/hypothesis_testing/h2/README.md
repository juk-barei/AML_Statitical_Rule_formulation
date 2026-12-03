# `hypothesis_testing/h2` — H2 Temporal Burstiness Pipeline
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

Runs Steps 4–8 for `H2` (`log1p_tx_lifetime_days` primary, `burst_ratio_usdt`
descriptive, `h2_pass_ge5` & `h2_pass_any_usdt` binary conjunction contrasts,
activity-band stratification, and seed-cluster bootstrap) over frozen Parquet.

Sampling is injected via `Sampler` (`shared/sampling.py`) against `H2_REQUEST`:
full-frame denominators and ICC come from `TransformedSnapshot`, while Steps 4–7
draw through `--sampler` (`capped` → `before_resampling`, `matched` →
`after_resampling`).

```bash
.venv/bin/python3 -m unittest src.scripts.hypothesis_testing.h2.tests.test_h2
.venv/bin/python3 -m src.scripts.hypothesis_testing.h2.main --sampler capped
```
