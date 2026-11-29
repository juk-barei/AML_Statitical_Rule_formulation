# `eda/univariate` — Lecture 02 Steps 2–3 Univariate EDA
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Generates reproducible Lecture 02 univariate numerical and categorical figures
plus paired CSV tables and `manifest.json` under `outputs/eda/univariate/` by
querying the frozen transformed Parquet snapshot read-only via DuckDB.

## Commands

```bash
python -m src.scripts.eda.univariate.main
python -m src.scripts.eda.univariate.main --seed 42 --max-per-cohort 15000
```

## Outputs (`outputs/eda/univariate/`)

1. `01_univariate_numerical_distributions.{png,csv}` — Sturges histograms + Gaussian KDE + full-frame mean/median + rule thresholds (`S2 <= 7d`, `S2 >= 0.75`, `S4 >= 0.50`, `S6 < 0.15`).
2. `02_univariate_skew_and_outliers.{png,csv}` — Full-frame sample skewness ($g_1$), zero-inflation share, and Tukey $1.5 \times \text{IQR}$ upper outlier rates across raw vs. `log1p` scales.
3. `03_monthly_tx_timeseries.{png,csv}` — Monthly valid transaction trend + 3-month moving average + stacked token composition (`TRX` vs. `USDT`).
4. `04_univariate_categorical_overview.{png,csv}` — Zero-baseline frequency bar charts for `wallet_class`, nested ordinal `min_hop_level` (strictly inside `suspicious` with cumulative %), H4 funding pattern, and valid `token_symbol`.

## Tests

```bash
python -m unittest src.scripts.eda.univariate.tests.test_eda_univariate
```
