# `eda/multivariate` — Lecture 02 Step 7 Exploratory Multivariate Preview
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Generates strictly **exploratory & non-inferential** multivariate preview plots
over frozen transformed `wallet_features.parquet` (explicitly excluding PCA,
LDA, and clustering per `tasks/hypothesis_testing/03_explore/07_multivariate_preview.md`).

## Commands

```bash
python -m src.scripts.eda.multivariate.main
```

## Outputs (`outputs/eda/multivariate/`)

1. `01_multivariate_pair_grid.{png,csv}` — 5×5 color-coded scatter-plot matrix with diagonal overlaid KDEs and Spearman $\rho$ annotations.
2. `02_multivariate_bubble_and_corr_diff.{png,csv}` — Bubble preview (`log1p_tx_lifetime_days` × `log1p_cv_delta_t_all`, sized by `log1p_usdt_volume`) alongside `r(illicit) - r(licit)` correlation shift heatmap.

## Tests

```bash
python -m unittest src.scripts.eda.multivariate.tests.test_eda_multivariate
```
