# Lecture 02 Bivariate EDA Mechanism (`eda/bivariate`)
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

## Mechanism

`src/scripts/eda/bivariate/` implements Lecture 02 Steps 4–6 over frozen
transformed `wallet_features.parquet`:

- **4-arm cohort integrity:** All comparisons preserve the 4 canonical levels
  (`illicit`, `suspicious`, `licit`, `unlabeled`) without pooling `unlabeled`
  into `licit`, highlighting `illicit vs. licit` as the clean independent contrast.
- **Strict hop nesting:** `compute_hop_numeric_summary()` filters explicitly to
  `wallet_class = 'suspicious' AND min_hop_level IS NOT NULL` (never crossing
  `wallet_class × hop`).
- **H4 zero-inflation hurdle (`plots_num_cat.py`):** Because `75.4%–98.6%` of
  eligible `jaccard_index` values are exact `0.0`, Plot 03 pairs `P(jaccard > 0)`
  (Wilson 95% CI) with conditional positive-only medians instead of a flat boxplot.
- **Sparse-cell guards (`metrics.py`):** `chi2_cramers_v()` flags any rule
  crosstab where `min_expected_cell < 5.0`.

## Verification

```bash
python -m unittest src.scripts.eda.bivariate.tests.test_eda_bivariate
python -m src.scripts.eda.bivariate.main
```
