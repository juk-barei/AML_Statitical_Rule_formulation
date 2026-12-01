# `hypothesis_testing/h6` — H6 Interval Consistency Pipeline
<!-- Last updated: 2026-12-01 | Edit count: 2 -->

Executes Steps 4–8 for `H6` (`log1p_cv_delta_t_all` + `log1p_cv_delta_t_out`
directional sensitivity, binary `h6_pass_all` & `h6_pass_out`, activity-band
stratification, and seed-cluster bootstrap) over frozen Parquet.

Full-frame binary contrasts (`proportions.csv`) and ICC come from
`TransformedSnapshot`; Steps 4–7 draw both `H6_ALL_REQUEST` and `H6_OUT_REQUEST`
via `Sampler` (`--sampler capped|matched`), routing outputs by
`sampler.output_stage`.

```bash
.venv/bin/python3 -m unittest src.scripts.hypothesis_testing.h6.tests.test_h6
.venv/bin/python3 -m src.scripts.hypothesis_testing.h6.main --sampler capped
```
