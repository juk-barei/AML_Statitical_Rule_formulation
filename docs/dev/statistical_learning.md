<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# Statistical Learning (`src/scripts/statistical_learning/`)

Two-track modeling over frozen transformed Parquet (`wallet_features.parquet`), never the live PostgreSQL mirror and never a globally pre-matched evaluation slice (`matched_cohort.parquet`).

- **Modules:** `shared/` (splitting, train-fold preprocessing, metrics/calibration), `rule_based/` (Phase-1 activity-stratified rules), `ml/` (Phase-2 Tier-1 GLM + Tier-2 GBDT), plus standalone `hong/` and combined `combined/` serving arms (see [`scoring_contracts.md`](scoring_contracts.md)).

---

## 1. Why `after_resampling` Shapes This Layer

1. **Simpson's Paradox (`H2`):** Unstratified `illicit` lives longer (`δ = +0.466`), but matched `illicit` lives **shorter** (`δ = −0.239`, strengthening to `−0.484` in `tx_100_plus`). Always condition lifetime on `activity_band`.
2. **Non-Monotonic Sign Flip (`H6`):** `log1p_cv_delta_t_all` flips sign across bands (`+0.574` in `tx_5_19` vs `−0.411` in `tx_100_plus`). Linear baselines require `activity_band × cv_delta_t` interaction terms (dropping the empty `tx_2_4` interaction).
3. **Zero-Inflated Hurdle (`H4`):** `jaccard_index` is `0.0` for `75.4%–98.6%` of eligible wallets, yet `P(J > 0)` is `2.5×` higher in `illicit`. Encode as hurdle `has_gas_overlap = (jaccard_index > 0)` + conditional magnitude.
4. **Seed Dependence & 1:304 Prior:** `suspicious` has `ICC = 0.044–0.266`; `illicit` (`17,046`) vs `licit` (`5,180,495`) is `1:304`. Evaluate with **PR-AUC**, **Recall@1%/5% FPR**, **Brier/ECE**, and **activity-stratified metrics** (never raw accuracy).

---

## 2. Splitting, Anti-Leakage & Scaling Boundary

- **Stateless (ETL) vs. Stateful (STL):** L3 ships only stateless `log1p_*`. Winsorization, `RobustScaler`/`StandardScaler`, imputation (paired with `elig_*` flags), and Platt calibration are **fit strictly on train folds**.
- **Cluster-Aware, 2D-Stratified CV:** `stratified_group_kfold_indices` (`n_splits=5`, seed `42`) groups by `COALESCE(primary_seed_address, wallet_address)` and stratifies by `(wallet_class, activity_band, has_usdt)`. Zero seed overlap between train and validation.
- **Temporal Forward Check (`attach_first_tx_ts`):** Uses `first_tx_ts` from `wallet_features.parquet` (or falls back to DuckDB `MIN(EPOCH(block_timestamp))` over `clean_transactions.parquet`).
- **Cohort separation:** Train/evaluate binary classification on `illicit` vs `licit` only; evaluate `suspicious` and `unlabeled` post-fit.
- **Leakage columns banned from `X`:** `in_accounts_table`, `in_illicit_accounts`, `in_licit_accounts`, `is_licit_seed`, `is_contaminated_licit_seed`, `from_contaminated_licit_seed`, `has_blacklist_timestamp`, `blacklisted_utc`, `min_hop_level`, `max_hop_level`, `seed_count`, `hop_row_count`, `primary_seed_address` (grouping key only), raw `trx_tx_count`/`trx_volume` (prefer `*_excl_4444`), `*_exact`, and `fee_trx`.

---

## 3. Two Tracks & Key Implementation Safeguards

- **Track 1 — Phase-1 Rule-Based (`rule_based/`):** Activity-gated sub-rules (`H2` burst + short lifetime, `H4` `J > 0` hurdle, `H6` banded CV) with train-fold-only threshold/weight calibration.
- **Track 2 — Phase-2 ML (`ml/`):**
  - **Tier-1 GLM (`WeightedLogisticRegression`):** Standardized continuous, eligibility, and interaction terms; scale-invariant L2 (`l2_reg = 1e-3`).
  - **Tier-2 `WeightedGBDT`:** Histogram-binned (`uint8`), `max_depth=3`, weighted quantile bins, active-weight normalization, and Platt calibration.
- **Memory safety (`full` mode):** Sequential CV fallback when `len(df) > 250,000` avoids duplicating `4.16M`-row frames across worker processes; vectorized group k-fold and `preserve_insertion_order = false` in DuckDB keep RAM bounded.
- **Calibration:** Out-of-fold Platt scaling corrects the `1:304` base rate when training on balanced/weighted folds.

## Verification

```bash
python -m src.scripts.statistical_learning.main --mode capped --stl-mode both
python -m src.scripts.statistical_learning.main --mode full --stl-mode both
```
