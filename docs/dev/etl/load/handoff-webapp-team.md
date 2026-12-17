# Transformed Data Handoff Guide — Web Application Team
<!-- Created: 2026-11-28 | Last updated: 2026-12-17 | Edit count: 4 -->

- **Scope:** How the web application team loads the pre-built `wallet_serving` bundle into managed PostgreSQL and serves `S1`–`S6` AML rules and `risk_score` via API.
- **Ready-to-load bundles (choose one from OneDrive):**
  - **Option A — Wallet table only (`2.5 GB`):** `webapp_serving_20261205T153341Z/` (`wallet_serving.csv`, `wallet_serving.sql`, `manifest.json`, `README.md`)
  - **Option B — Wallet table + hop lineage (`3.7 GB`):** `webapp_serving_20261205T153950Z/` (same files plus `wallet_hop_serving.csv`, `6,965,210` rows)
  - Both are built from snapshot `phase1_transformed_transform_20261127T224625Z` and rule config `2026-12-04_12-36-06_layhok14_rule_config.json`. *(Note: `outputs/etl/load/` is gitignored; both folders are uploaded to **OneDrive** for download.)*
- **Related:** [`WA_guides.md`](../../WA_guides.md), [`docs/dev/hypothesis_testing/general/all_hypothesis.md`](../../hypothesis_testing/general/all_hypothesis.md).

---

## 1. Load Steps (3 Steps)

Everything is pre-filtered (`clean_transactions` and `*_exact` removed), joined, and pre-scored (`s1_pass`–`s6_pass`, `s5_score`, `risk_score`).

1. **Verify checksum:** Compare `sha256sum wallet_serving.csv` against `manifest.json`.
2. **Create table & bulk-load unindexed (`wallet_serving.sql`):**
   ```sql
   -- 1. Run CREATE TABLE IF NOT EXISTS wallet_serving (...) from wallet_serving.sql
   -- 2. Bulk load:
   \copy wallet_serving FROM 'wallet_serving.csv' WITH (FORMAT csv, HEADER true)
   ```
3. **Create `PRIMARY KEY (address)`, secondary indexes, and `ANALYZE`** using the index block in `wallet_serving.sql`. Verify `COUNT(*) = 9,876,867`, then grant `SELECT` only to the web API user (`< 5 ms` point lookups).

---

## 3. `wallet_serving` Column Contract & UI Rules

`wallet_serving.csv` includes:
- **Identity & cohort:** `address`, `wallet_class`, `min_hop_level`, `primary_seed_address`, `seed_count`, `blacklisted_utc`
- **Summary metrics:** `total_tx_count`, `usdt_tx_count`, `trx_tx_count_excl_4444`, `usdt_volume`, `tx_lifetime_days`
- **Rule metrics (`S1`–`S6`):** `min_passthrough_sec_usdt`, `in_out_vol_ratio_usdt`, `burst_ratio_usdt`, `burst_ratio_usdt_any`, `in_degree_usdt`, `out_degree_usdt`, `fan_out_in_ratio_usdt`, `amount_cv_usdt`, `jaccard_index`, `cv_delta_t_all`
- **Model inputs (for live/unseen or Phase-2 ML scoring):** `log1p_*`, `elig_*`
- **Precomputed rule flags & score:** `s1_pass`, `s2_pass`, `s3_pass` (`NULL` until 1.5h windowed S3 batch runs), `s4_pass`, `s5_score`, `s6_pass`, `risk_score`, `snapshot_id`, `updated_at`

### UI & API Rules

1. **Never display `unlabeled` as `licit` or "safe".** Label the four cohorts distinctly: `illicit` (`17,046`), `suspicious` (`3,959,525`), `licit` (`5,180,495`), and `unlabeled` (`719,801` — unverified/provisional).
2. **Respect `NULL` eligibility:** A `NULL` in `s1_pass`–`s6_pass`, `jaccard_index`, `burst_ratio_usdt`, or `cv_delta_t_all` means **insufficient activity / ineligible**, **not zero risk**. Render `"N/A (insufficient transactions)"` rather than `0.0`.
3. **Use `trx_tx_count_excl_4444` for TRX UI metrics:** Excludes the `4444.444444` TRX spam artifact present in licit wallets.
4. **Unseen live wallets (`404` in `wallet_serving`):** Return `"Address not in static snapshot"` (or score behavioral features live without `s5_score` graph history). For `0–1` tx wallets, do not fill missing features with `0`; return `"Insufficient data / Ineligible (0–1 tx)"`.
5. **Explainability:** Return both per-rule status (`s1_pass`–`s6_pass`, `s5_score`, and underlying metric) and an overall summary alongside `risk_score`.

---

## 4. Optional: Live Scoring & Separate-Repo Note

- **You do NOT need any Python modules from `data_analysis` for static `wallet_serving` lookups(rule-based):** `risk_score` and `s1_pass`–`s6_pass` are already precomputed in `wallet_serving.csv`.
- **Do NOT install or copy the full `data_analysis` repo into the web app** (it pulls in ETL, DuckDB, and scientific/plotting dependencies your API does not need).
- **If you score unseen live wallets or run Phase-2 ML (`glm` / `gbdt`) at API runtime:**
  - `2026-12-04_12-36-06_layhok14_rule_config.json` and `2026-12-04_12-57-31_layhok14_ml_model.json` are **100% self-contained** (all thresholds, weights, Platt calibration, scaling stats, and GBDT trees are stored in the JSON).
  - For a separate codebase, either ask the data team to precompute `glm_score` / `gbdt_score` into `wallet_serving.csv` (Phase 2) or extract a single standalone inference file (~100 lines, no `pandas`/`scipy` needed) matching `predict_wallet_from_rule_config` and `predict_wallet_from_ml_model` in `src/scripts/statistical_learning/`.

---

## 5. H1 Average Holding Time Sidecar (`transformed_avg_holding_time/`)

`wallet_features.parquet` (and the `2026-12-05` `wallet_serving` bundle) only ships `min_passthrough_sec_usdt` (the MIN proxy), not proportional average holding time (`avg_hold_time_prop`). To support Hong's redesigned H1 rule (`S_h1(w) = 1[avg_hold_time_prop(w) >= tau_h1]`) without rerunning PostgreSQL ETL, a standalone sidecar Parquet is exported from the same frozen snapshot (`phase1_transformed_transform_20261127T224625Z`):

- **Folder:** `outputs/etl/load/transformed_avg_holding_time/`
  - `s1_hold_time_wallet.parquet` — one row per eligible wallet (`usdt_in_volume > 0 AND usdt_out_volume > 0`), keyed by `wallet_address`
  - `manifest.json` — `snapshot_id` (`phase1_transformed_transform_20261127T224625Z`), `row_count`, `columns`, and `sha256`
- **Key columns:** `wallet_address`, `wallet_class`, `avg_hold_time_prop` (primary H1 metric, seconds), `median_hold_time_prop`, `min_hold_time_prop`, `avg_hold_time_fifo`, `median_hold_time_fifo`, `min_hold_time_fifo`, `matched_vol`, `excess_out_vol`.
- **Joining & NULL semantics:**
  - `LEFT JOIN` onto `wallet_features.parquet` / `wallet_serving` on `wallet_address` (same `snapshot_id`, no ETL rerun needed).
  - Wallets absent from `s1_hold_time_wallet.parquet` (or with `NULL` `avg_hold_time_prop`) are **ineligible** for H1 (`S_h1 = 0` in scoring; render `"N/A (insufficient transactions)"` in UI, never `0.0` seconds).
