# `eda/bivariate` — Lecture 02 Steps 4–6 Bivariate EDA
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Generates Lecture 02 numerical–numerical, 4-arm numerical–categorical (plus H4
hurdle & strictly nested `suspicious` hop gradient), and categorical–categorical
contingency plots with paired CSVs and `manifest.json` under `outputs/eda/bivariate/`.

## Commands

```bash
python -m src.scripts.eda.bivariate.main
python -m src.scripts.eda.bivariate.main --seed 42 --max-per-cohort 12000
```

## Outputs (`outputs/eda/bivariate/`)

1. `01_bivariate_num_num_relationships.{png,csv}` — H2/H4/H6 scatter plots with OLS line, Pearson $r$, Spearman $\rho$, and diverging correlation heatmap.
2. `02_bivariate_4arm_comparison.{png,csv}` — 3×3 grid of side-by-side boxplots, overlaid KDEs, and full-frame mean ± SD + jitter strip across `illicit`, `suspicious`, `licit`, `unlabeled`.
3. `03_bivariate_h4_hurdle_and_hops.{png,csv}` — H4 zero-vs-nonzero hurdle rate (Wilson 95% CIs) + conditional positive median, alongside strictly nested `suspicious` hop 1–5 median/IQR gradients.
4. `04_bivariate_cat_cat_rule_passes.{png,csv}` — Grouped rule pass rates (Wilson 95% CIs) and annotated contingency heatmap with Pearson $\chi^2$, Cramér's $V$, and sparse-cell guards.

## Tests

```bash
python -m unittest src.scripts.eda.bivariate.tests.test_eda_bivariate
```
