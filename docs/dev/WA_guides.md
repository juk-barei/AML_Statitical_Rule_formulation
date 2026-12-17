# WA Team Guide & Setup (`wallet_serving`)
<!-- Last updated: 2026-12-16 | Edit count: 2 -->

Use this guide if you are on the Web Application (WA) team integrating the `wallet_serving` layer, `S1`–`S6` APIs, and calibrated Statistical Learning configs.

> **Newcomers running the analysis pipeline:** Use the default QuickStart in [`README.md`](../../README.md).
> **DEP team / full-stack ETL:** See [`DEP_guides.md`](DEP_guides.md).

## Prerequisites

Run commands from `dev/data_analysis`:

```bash
uv sync
uv pip install -e .
```

## Delivered Artifacts (Handoff Bundle)

1. **Frozen transformed Parquet snapshot** (`outputs/etl/load/phase1_transformed_transform_20261127T224625Z/`):
   - Required for serving DB: `wallet_features.parquet`, `cohort_wallet.parquet`, `manifest.json` (plus `clean_wallet_hops.parquet` if rendering hop paths).
   - Skip `clean_transactions.parquet` (`2.65 GB`, `26.19M` rows) in the live serving database.
2. **Calibrated Rule-Based Serving Bundle** (`outputs/statistical_learning/rule_based/full/`):
   - Runtime config: `2026-12-04_12-36-06_layhok14_rule_config.json` (scored via `src/scripts/statistical_learning/rule_based/model.py::predict_wallet_from_rule_config`) + `*_manifest.json`, `layhok14_cv_metrics.csv`, `layhok14_rule_weights.csv`.
3. **Calibrated ML Serving Bundle** (`outputs/statistical_learning/ml/full/`):
   - Runtime model: `2026-12-04_12-57-31_layhok14_ml_model.json` (scored via `src/scripts/statistical_learning/ml/model.py::predict_wallet_from_ml_model`, `tier="glm"` or `"gbdt"`) + `*_manifest.json`, `layhok14_coefficients.csv`, `layhok14_cv_metrics.csv`, `*_pr_and_calibration.png`.
4. **Combined Phase-1 All-Rule Serving Bundle** (`outputs/statistical_learning/combined/full/`):
   - Runtime config: latest `*_combined_score_config.json` (scored via `src/scripts/statistical_learning/combined/main.py::predict_combined_score` / `predict_combined_tier` / `predict_h5_proximity`) + manifest/CV metrics/thresholds/weights/operating points/PR-calibration PNG. This is the single `risk_score`/`risk_tier` source for H1/H3/H2/H4/H6 + separate H5; contract: [`statistical_learning/combined-all-rules-score.md`](statistical_learning/combined-all-rules-score.md) and handoff §6.3.

## `wallet_serving` Setup & Contract

1. Review the full `wallet_serving` schema (including `elig_*` and `log1p_*` scoring inputs), DuckDB vs. `extract/main.py --source parquet` ingestion notes, post-COPY indexing contract, and Python scoring snippet in:
   - [`docs/dev/etl/load/handoff-webapp-team.md`](etl/load/handoff-webapp-team.md)

