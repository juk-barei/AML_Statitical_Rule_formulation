# `hypothesis_testing/h6` — H6 Interval Consistency Pipeline
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Executes Steps 4–8 for `H6` (`log1p_cv_delta_t_all` + `log1p_cv_delta_t_out`
directional sensitivity, binary `h6_pass_all` & `h6_pass_out`, activity-band
stratification, and seed-cluster bootstrap) over frozen Parquet.

```bash
python -m unittest src.scripts.hypothesis_testing.h6.tests.test_h6
python -m src.scripts.hypothesis_testing.h6.main
```
