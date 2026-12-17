# WA Team Guide & Setup (`wallet_serving`)
<!-- Last updated: 2026-12-17 | Edit count: 5 -->
Use this guide if you are on the Web Application (WA) team integrating the `wallet_serving` table and the combined Phase-1 risk score into PostgreSQL and your API.

> **You do NOT need to run the ETL pipeline, filter Parquet files, join tables, or run statistical-learning scripts.** Everything is pre-filtered, joined, and pre-scored for you in the exported serving bundle.

## Delivered Artifacts

1. **Ready-to-Load Serving Bundles (download one from OneDrive, `outputs/etl/load/` is gitignored because pushing it is too heavy and unnecessary):**
   Choose whichever folder matches your UI scope (both are uploaded to **OneDrive**):
   - **Option A — Wallet table only (`2.5 GB`):** `webapp_serving_20261205T153341Z/`
     - `wallet_serving.csv` (`9,876,867` wallets): Pre-joined `wallet_features` + `cohort_wallet` with `*_exact` and raw transaction tables removed, and the final score fields precomputed.
     - `wallet_serving.sql`: `CREATE TABLE`, `\copy` command, and post-load `PRIMARY KEY` / secondary indexes.
     - `manifest.json`: Row counts and SHA-256 checksums.
   - **Option B — Wallet table + hop lineage (`3.7 GB`):** `webapp_serving_20261205T153950Z/`
     - Everything in Option A, plus `wallet_hop_serving.csv` (`6,965,210` hop edges, `1.3 GB`) and the `wallet_hop_serving` table/index SQL in `wallet_serving.sql` if your UI renders seed-to-wallet hop paths.

2. **Combined Phase-1 All-Rule Serving Bundle** (`outputs/statistical_learning/combined/full/`):
   - Runtime config: `2026-12-16_12-46-14_kimhong_combined_score_config.json` (always read parameters from the JSON; do not hardcode them).
   - Contract: [`statistical_learning/combined-all-rules-score.md`](statistical_learning/combined-all-rules-score.md).
   - This is the final Phase-1 score source for **H1 + H3 + H2 + H4 + H6**; the exported bundle already includes H1 `avg_hold_time_prop` and all precomputed score/flag fields.
   - **H5 is separate:** `h5_proximity_le2` (`d ≤ 2`) is exported as a flag, never part of the weighted score.
   - Hok's Phase-2 ML model (`ml_model.json`, GLM/GBDT) is **not** included in the combined Phase-1 score.

3. **Separate-arm configs (reference only):**
   - Hok rule-based arm: `outputs/statistical_learning/rule_based/full/2026-12-04_12-36-06_layhok14_rule_config.json`
   - Hok Phase-2 ML arm: `outputs/statistical_learning/ml/full/2026-12-04_12-57-31_layhok14_ml_model.json`
   - These are **not** the combined `risk_score`; use the combined bundle/config above.

## Final Score Contract

The combined score is a calibrated probability over activity-band-conditioned binary rule indicators:

```text
R(w) = β0 + Σ_b a_b·B_b(w) + Σ_i Σ_j β_{i,j}·s_{i,j}(w)
p(w) = Platt(R(w))
risk_score = p(w) ∈ [0, 1]
risk_tier  = low | medium | high | none   (from cross-fitted operating thresholds)
```

- `B_b(w)` are the activity-band indicators.
- `s_{i,j}(w) ∈ {0, 1}` are the rule indicators, including H4 as the `J(w) > 0` hurdle and H3 as the labelled lifetime topology proxy (not S3).
- H5 is separate: `h5_proximity_le2 = (graph_distance_hops <= 2)`; missing graph distance is unknown/NULL, never `0`.
- Do not use the deprecated draft `s1_pass`, `s3_pass`, or `s5_score` as the combined risk score.

### H3 and H5 in this bundle

- **H3:** use `hong_h3_lifetime_proxy`; it is a **lifetime topology proxy, not S3**. `s3_pass` is `NULL`/reserved; do not use it.
- **H5:** separate `h5_proximity_le2` flag, never part of `risk_score`. In the current bundle, no H5 distance file was supplied, so both `graph_distance_hops` and `h5_proximity_le2` are `NULL`. Display **"H5 unavailable"**, never `FALSE` or `0`. Do not use `s5_score`.

## Quick Load into PostgreSQL

1. Verify `wallet_serving.csv` against `manifest.json` (`sha256sum wallet_serving.csv`).
2. Create the unindexed table using the first block of `wallet_serving.sql`.
3. Bulk-load the CSV:
   ```sql
   \copy wallet_serving FROM 'wallet_serving.csv' WITH (FORMAT csv, HEADER true)
   ```
4. Create `PRIMARY KEY (address)`, secondary indexes, and `ANALYZE` using the second block of `wallet_serving.sql`.

## Detailed Reference

For the full column schema, H1/H5 interim input details, UI edge cases, and scoring notes, see [`docs/dev/etl/load/handoff-webapp-team.md`](etl/load/handoff-webapp-team.md).
The WA team only needs this guide for loading and using the final serving bundle. The final serving bundle has H1 `avg_hold_time_prop` and score fields precomputed; WA does not join the H1 artifact.
