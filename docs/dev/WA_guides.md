# WA Team Guide & Setup (`wallet_serving`)
<!-- Last updated: 2026-12-05 | Edit count: 2 -->
Use this guide if you are on the Web Application (WA) team integrating the `wallet_serving` table and `S1`–`S6` risk scores into PostgreSQL and your API.

> **You do NOT need to run the ETL pipeline, filter Parquet files, or join tables.** Everything is pre-filtered, joined, and pre-scored for you in the exported serving bundle.

## Delivered Artifacts

1. **Ready-to-Load Serving Bundles (download one from OneDrive, `outputs/etl/load/` is gitignored because pushing it is too heavy and unnecessary):**
   Choose whichever folder matches your UI scope (both are uploaded to **OneDrive**):
   - **Option A — Wallet table only (`2.5 GB`):** `webapp_serving_20261205T153341Z/`
     - `wallet_serving.csv` (`9,876,867` wallets): Pre-joined `wallet_features` + `cohort_wallet` with `*_exact` and raw transaction tables removed, and `s1_pass`–`s6_pass`, `s5_score`, and `risk_score` precomputed.
     - `wallet_serving.sql`: `CREATE TABLE`, `\copy` command, and post-load `PRIMARY KEY` / secondary indexes.
     - `manifest.json`: Row counts and SHA-256 checksums.
   - **Option B — Wallet table + hop lineage (`3.7 GB`):** `webapp_serving_20261205T153950Z/`
     - Everything in Option A, plus `wallet_hop_serving.csv` (`6,965,210` hop edges, `1.3 GB`) and the `wallet_hop_serving` table/index SQL in `wallet_serving.sql` if your UI renders seed-to-wallet hop paths.

2. **Rules & Model Configs (no `data_analysis` code import needed for Phase 1):**
   - `wallet_serving.csv` already has `risk_score` and `s1_pass`–`s6_pass` precomputed, so your web backend does **not** need to install or copy any Python modules from this repo.
   - Only if you build live unseen-wallet scoring or Phase-2 ML scoring at API runtime: both JSONs below are self-contained (all thresholds, weights, scaling stats, and trees live inside the JSON — ask the data team for a standalone scorer or precomputed ML columns rather than importing the full `data_analysis` repo):
     - Rule-based (Phase 1): [`outputs/statistical_learning/rule_based/full/2026-12-04_12-36-06_layhok14_rule_config.json`](../../outputs/statistical_learning/rule_based/full/2026-12-04_12-36-06_layhok14_rule_config.json)
     - ML Tier-1 GLM + Tier-2 GBDT (Phase 2): [`outputs/statistical_learning/ml/full/2026-12-04_12-57-31_layhok14_ml_model.json`](../../outputs/statistical_learning/ml/full/2026-12-04_12-57-31_layhok14_ml_model.json)
**Note**: all of those are just from Layhok part not Hong part yet.
## Quick Load into PostgreSQL

1. Verify `wallet_serving.csv` against `manifest.json` (`sha256sum wallet_serving.csv`).
2. Create the unindexed table using the first block of `wallet_serving.sql`.
3. Bulk-load the CSV:
   ```sql
   \copy wallet_serving FROM 'wallet_serving.csv' WITH (FORMAT csv, HEADER true)
   ```
4. Create `PRIMARY KEY (address)`, secondary indexes, and `ANALYZE` using the second block of `wallet_serving.sql`.

For column definitions, rule readiness (`S1`–`S6`), and UI display rules, see [`docs/dev/etl/load/handoff-webapp-team.md`](etl/load/handoff-webapp-team.md).
