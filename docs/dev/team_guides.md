<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 2 -->
# Team Guides (`DEP` & `WA`)

Quick onboarding guides for the Data Engineering & Pipeline (`DEP`) team and Web Application (`WA`) team. Newcomers running analysis from pre-exported Parquet files should use the QuickStart in [`README.md`](../../README.md).

---

## 1. DEP Team — Full-Stack ETL Setup (Online DB → Downstream)

Run from `dev/data_analysis`:

```bash
uv sync
uv pip install -e .
```

1. Copy `src/.env.example` to `src/.env` and fill in database connection variables. Never commit or print `src/.env`.
2. Check ingestion status:
   ```bash
   python -m src.scripts.etl.extract.main --status
   ```
   Rules: [`src/scripts/etl/README.md`](../../src/scripts/etl/README.md).
3. Run the full pipeline from ETL (`--mode capped` if compute is limited):
   ```bash
   python main.py --include-etl --mode full
   ```
4. DS / Hypothesis Testing handoff (`H1`–`H6` / ML): see [`etl_load.md`](etl_load.md) §2.

---

## 2. WA Team — Serving Bundle Setup (`wallet_serving`)

> **You do NOT need to run ETL, filter Parquet files, join tables, or run ML scripts.** Everything is pre-filtered, joined, and pre-scored.

### Delivered Artifacts (OneDrive; `outputs/etl/load/` is gitignored)

- **Option A — Wallet table only (`2.5 GB`):** `webapp_serving_20261205T153341Z/`
  - `wallet_serving.csv` (`9,876,867` wallets; `*_exact` and raw tx tables removed; score fields precomputed).
  - `wallet_serving.sql` (`CREATE TABLE`, `\copy`, post-load `PRIMARY KEY` / secondary indexes).
  - `manifest.json` (row counts + SHA-256 checksums).
- **Option B — Wallet table + hop lineage (`3.7 GB`):** `webapp_serving_20261205T153950Z/`
  - Everything in Option A plus `wallet_hop_serving.csv` (`6,965,210` hop edges, `1.3 GB`).
- **Combined Phase-1 All-Rule Serving Config:** `outputs/statistical_learning/combined/full/2026-12-16_12-46-14_kimhong_combined_score_config.json` (read parameters from JSON; do not hardcode). Contract: [`scoring_contracts.md`](scoring_contracts.md).
  - Merges **H1 + H3 + H2 + H4 + H6**; **H5** (`h5_proximity_le2`, `d <= 2`) is exported separately and never inside the weighted score.
  - Hok's Phase-2 ML model (`ml_model.json`) is **not** included in the combined Phase-1 score.

### Final Score Contract

```text
R(w) = β0 + Σ_b a_b·B_b(w) + Σ_i Σ_j β_{i,j}·s_{i,j}(w)
p(w) = Platt(R(w))
risk_score = p(w) ∈ [0, 1]
risk_tier  = low | medium | high | none   (cross-fitted operating thresholds)
```

- `B_b(w)`: activity-band indicators.
- `s_{i,j}(w) ∈ {0, 1}`: rule indicators (H4 `J(w) > 0` hurdle; H3 labeled lifetime topology proxy, not S3).
- H5 is separate: `h5_proximity_le2 = (graph_distance_hops <= 2)`; missing distance is `NULL`, never `0`.
- Do **not** use deprecated draft `s1_pass`, `s3_pass`, or `s5_score`.

### H3 and H5 in this bundle

- **H3:** use `hong_h3_lifetime_proxy`; it is a **lifetime topology proxy, not S3**. `s3_pass` is `NULL`/reserved; do not use it.
- **H5:** separate `h5_proximity_le2` flag, never part of `risk_score`. In the current bundle, no H5 distance file was supplied, so both `graph_distance_hops` and `h5_proximity_le2` are `NULL`. Display **"H5 unavailable"**, never `FALSE` or `0`. Do not use `s5_score`.

### Quick Load into PostgreSQL

1. Verify `wallet_serving.csv` against `manifest.json` (`sha256sum wallet_serving.csv`).
2. Run the `CREATE TABLE` block of `wallet_serving.sql` (unindexed).
3. Bulk load:
   ```sql
   \copy wallet_serving FROM 'wallet_serving.csv' WITH (FORMAT csv, HEADER true)
   ```
4. Run the second block of `wallet_serving.sql` (`PRIMARY KEY (address)`, secondary indexes, `ANALYZE`).

Full column schema, UI edge cases, and scoring notes: [`handoff_webapp.md`](handoff_webapp.md).
