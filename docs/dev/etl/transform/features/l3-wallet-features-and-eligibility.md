# L3 Wallet-Grain H1–H6 Features & Eligibility (`etl/transform/features`)
<!-- Created: 2026-11-27 | Last updated: 2026-12-09 | Edit count: 3 -->

- **Code:** `src/scripts/etl/transform/features/{rules.py,01_feat_scalar.sql,02_feat_degrees_and_h4.sql,03_feat_usdt_temporal.sql,04_feat_h6_cv.sql,06_feat_hold_time.py,05_wallet_features.sql,main.py}`
- **Tests:** `src/scripts/etl/transform/features/tests/test_features.py`
- **Evidence:** `outputs/etl/transform/profile/raw/{local_wallet_distributions,local_feature_nflow}.csv`

## Mechanism

L3 reads **only L1 (`transform.clean_transactions`) and L2 (`transform.cohort_wallet`)** — never L0 raw schemas (`02-layers-and-boundaries.md`) — and decomposes feature computation into 5 sequential SQL steps plus one streamed Python step so an 8 GB host never builds multiple 50M-row `COUNT(DISTINCT)` hash tables concurrently:

1. **`01_feat_scalar.sql`**: scalar counts, volumes, `zero_tx_count`, earliest valid epoch `first_tx_ts` (powering downstream `temporal_era_split`), H2 `tx_lifetime_days`, H3 `amount_cv_usdt`, plus sensitivity metrics (`trx_tx_count_excl_4444`, `trx_volume_excl_4444`, `trx_tx_count_nodust`). `fee_trx` is excluded by design because `licit.transactions.fee_trx` is 100% zero (schema-origin leakage).
2. **`02_feat_degrees_and_h4.sql`**: deduplicates distinct directed edges (`from_address <> to_address`, excluding self-transfers) once into `_stg_distinct_edges`, computes H3 counterparty degrees and H4 `jaccard_index`, then immediately drops `_stg_distinct_edges`.
3. **`03_feat_usdt_temporal.sql`**: computes H1 `min_passthrough_sec_usdt` using an explicit `ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING` frame (deterministic `IN` before `OUT` tie-break) and H2 `burst_ratio_usdt` / `burst_ratio_usdt_any` using a 1-hour `RANGE` calendar window.
4. **`04_feat_h6_cv.sql`**: pre-filters via `EXISTS` to wallets with `total_tx_count >= 5`, skipping ~8.5M inactive wallets before computing `cv_delta_t_all` and directional `cv_delta_t_out`.
5. **`06_feat_hold_time.py` (Python streaming, not SQL)**: computes H1 `avg/median/min_hold_time_{prop,fifo}` by walking each eligible wallet's USDT events in time order. Holding time is a *sequential* fold (each OUT reads and mutates the running funding pool), which is impractical as a set-based query over 26M events; the ETL README permits a dedicated writer script under `src/scripts/etl/`. Events stream from PostgreSQL (`stream_results=True`) one wallet at a time; the pure matcher is reused from the EDA module until it is relocated to ETL after the EDA branch merges (follow-up). Writes `_stg_feat_hold_time`.
6. **`05_wallet_features.sql`**: left-joins all 5 staging tables onto `transform.cohort_wallet` (preserving all `9,876,867` wallets including the `27,017` hop-only wallets), adds stateless `log1p_*` transforms, explicit `elig_*` gates, and the joint S1 flags (`s1_pass_avg` = avg hold ≤900 s AND ratio ≥0.95; `s1_pass_min` = MIN proxy AND ratio), orders by `(wallet_class, wallet_address)` for Parquet row-group pruning, adds `PRIMARY KEY (wallet_address)`, and drops all `_stg_*` tables.

## Boundary Decisions

- **Full `H1`–`H6` scope before export:** Teammates own `H1`/`H3`/`H5` and the web app; narrowing to `H2`/`H4`/`H6` happens only **after** `transform.wallet_features` is exported via `load/main.py --stage transformed`.
- **Stateless vs. stateful scaling:** Only stateless `log1p_*` columns live in L3 (`log1p_tx_lifetime_days` reduces skewness from `2.25–5.50` to `-0.72..+0.25`). Stateful scalers (`RobustScaler`, `StandardScaler`, Winsorization) belong strictly in `src/scripts/statistical_learning/` fit on training folds only.
- **No silent drops:** Ineligible wallets stay in `transform.wallet_features` with `NULL` feature values and `elig_* = FALSE`, accounted for in `outputs/etl/transform/features/feature_nflow.csv`.
- **Deliberate SQL deviation for hold-time:** the sequential FIFO/proportional matcher is a documented exception to "transform in SQL"; it is a streamed pure-Python writer step (not pandas) producing a staging table that SQL then joins.

## Verification

```bash
python -m src.scripts.etl.transform.features.tests.test_features
python -m src.scripts.etl.transform.features.main --dry-run
```
