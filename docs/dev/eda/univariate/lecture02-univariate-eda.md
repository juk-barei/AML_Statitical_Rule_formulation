# Lecture 02 Univariate EDA Mechanism (`eda/univariate`)
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

## Mechanism

`src/scripts/eda/univariate/` implements Lecture 02 Steps 2–3 over frozen
transformed Parquet snapshots (`wallet_features.parquet`,
`clean_transactions.parquet`) through `src/scripts/eda/_shared/snapshot_io.py`:

- **Full-frame SQL summaries (`metrics.py`):** Every mean, median, IQR, sample
  skewness $g_1$, Tukey upper fence ($Q_3 + 1.5 \times \text{IQR}$), exact
  outlier count, monthly trend, and categorical frequency is computed across the
  full `9,876,867`-wallet / `26.09M`-valid-tx frame inside DuckDB SQL.
- **Deterministic bounded sampling for density/histograms (`plots_numerical.py`):**
  Sturges histograms and Gaussian KDE curves draw a deterministic seeded
  stratified sample (`illicit` census + capped non-illicit arms) while stamping
  exact full-frame `mean`, `median`, `n_eligible`, `zero_share`, and `g1`.
- **Strict hop nesting (`plots_categorical.py`):** `min_hop_level` frequencies
  and cumulative ordinal shares filter explicitly to `wallet_class = 'suspicious'`
  rather than `primary_seed_address IS NOT NULL`.

## Limits

- `01_univariate_numerical_distributions.png` draws histograms/KDEs from the
  stratified sample (default `max_per_cohort=15,000`, `illicit` census) rather
  than plotting 9.88M raw points in matplotlib; all summary statistics in the
  paired CSV are exact full-frame DuckDB values.

## Verification

```bash
python -m unittest src.scripts.eda.univariate.tests.test_eda_univariate
python -m src.scripts.eda.univariate.main
```
