# `eda/additional` — Threshold Sweeps, Artifact Sensitivities & Phase-1 n-Flow
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Analytics outside Lecture 02 Steps 1–7 required to audit Phase-1 rules (`S2`,
`S4`, `S6`) and data-frame asymmetries over frozen transformed Parquet.

## Commands

```bash
python -m src.scripts.eda.additional.main
```

## Outputs (`outputs/eda/additional/`)

1. `01_rule_threshold_sweeps.{png,csv}` — Full-frame pass-rate curves across candidate cutoffs for S2 lifetime/burst, S4 Jaccard, and S6 CV.
2. `02_artifact_and_dust_sensitivities.{png,csv}` — TRX `4444.444444` & 1-SUN dust eligibility sensitivity + H4 baseline vs. no-dust TRX Jaccard comparison.
3. `03_activity_band_stratification.{png,csv}` — H2 lifetime and H6 CV medians within matched total-tx activity bands.
4. `04_phase1_nflow_reconciliation.{png,csv}` — Exact `wallet_class × filter` n-flow retention matrix reconciled against `wallet_features.parquet`.

## Tests

```bash
python -m unittest src.scripts.eda.additional.tests.test_eda_additional
```
