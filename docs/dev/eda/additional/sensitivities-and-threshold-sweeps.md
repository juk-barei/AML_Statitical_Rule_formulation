# Additional EDA Sensitivities & Threshold Sweeps (`eda/additional`)
<!-- Last updated: 2026-12-03 | Edit count: 2 -->

Houses full-frame DuckDB diagnostics outside Lecture 02 Steps 1–7:
- **Rule threshold sweeps (`plots_sweeps.py`):** Evaluates candidate cutoffs around S2 (`tx_lifetime_days <= cutoff AND burst_ratio_usdt >= 0.75` and symmetric `tx_lifetime_days <= 7.0 AND burst_ratio_usdt >= cutoff`), S4 (`0.50`), and S6 (`0.15`) so baseline cutoffs reconcile across panels.
- **Sessionized H6 inter-arrival sensitivity (`compute_h6_sessionization_metrics`):** Aggregates all-direction (`from_address UNION ALL to_address`) valid transactions ordered by `(block_timestamp, tx_hash)`, matching L3 `cv_delta_t_all`.
- **Artifact & dust sensitivities (`plots_sensitivities.py`):** Quantifies the licit-only `4444.444444` TRX artifact (`trx_volume_excl_4444`) and recomputes H4 Jaccard over `clean_transactions.parquet` with `is_1sun_dust = FALSE` to verify whether 1-SUN TRX dust dilutes funder overlap.
- **Activity-band stratification:** Compares `illicit` vs. `licit` inside matched total-tx strata (`2–4`, `5–19`, `20–99`, `100+`) to separate behavioral signal from the `100` vs. `1` median-tx sampling-frame gap.
- **Unified Phase-1 n-flow:** Reconciles exact `wallet_class × filter` counts directly against `wallet_features.parquet`.

## Verification

```bash
python -m unittest src.scripts.eda.additional.tests.test_eda_additional
python -m src.scripts.eda.additional.main
```
