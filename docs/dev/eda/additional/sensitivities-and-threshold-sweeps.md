# Additional EDA Sensitivities & Threshold Sweeps (`eda/additional`)
<!-- Last updated: 2026-11-29 | Edit count: 1 -->

Houses full-frame DuckDB diagnostics outside Lecture 02 Steps 1–7:
- **Rule threshold sweeps (`plots_sweeps.py`):** Evaluates candidate cutoffs around S2 (`7d`, `0.75`), S4 (`0.50`), and S6 (`0.15`).
- **Artifact & dust sensitivities (`plots_sensitivities.py`):** Quantifies the licit-only `4444.444444` TRX artifact (`trx_volume_excl_4444`) and recomputes H4 Jaccard over `clean_transactions.parquet` with `is_1sun_dust = FALSE` to verify whether 1-SUN TRX dust dilutes funder overlap.
- **Activity-band stratification:** Compares `illicit` vs. `licit` inside matched total-tx strata (`2–4`, `5–19`, `20–99`, `100+`) to separate behavioral signal from the `100` vs. `1` median-tx sampling-frame gap.
- **Unified Phase-1 n-flow:** Reconciles exact `wallet_class × filter` counts directly against `wallet_features.parquet`.

## Verification

```bash
python -m unittest src.scripts.eda.additional.tests.test_eda_additional
python -m src.scripts.eda.additional.main
```
