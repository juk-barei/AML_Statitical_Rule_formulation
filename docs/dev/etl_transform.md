<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# ETL Transform (`src/scripts/etl/transform/`)

All transform steps read L0 (`illicit.*`, `licit.*`) **strictly read-only** and materialize derived tables in PostgreSQL schema `transform`. Features for **all hypotheses (`H1`–`H6`)** are built before export.

- **Modules:** `src/scripts/etl/transform/{profile,clean,cohort,features}/`
- **Tests:** `test_clean.py`, `test_cohort.py`, `test_features.py`, `test_profile_stage.py`, `test_compare_stages.py`

---

## 1. Stage Profiling (`profile/`)

- **PostgreSQL parts** (`local`, `quality`, `overlap`, `features` smoke mode, `benchmarks`) query the local mirror read-only via `PostgresDataset`.
- **Full-frame stage profiling** (`--parts stage --stage {raw,transformed}`) runs **DuckDB** directly over frozen Parquet snapshots in `outputs/etl/load/` with ephemeral session-local `TEMP TABLE`s (`memory_limit=6GB`, `threads=4`, spill to `/tmp/duckdb_stage_profile`, deleted in `finally`).
- **Why DuckDB here:** Unindexed L0 heaps stalled full-frame joins (`cohort_priority_join`: 29.1 s, 104,349 temp blocks spilled). DuckDB scans columnar Parquet and decomposes `feat_scalar`, `distinct_edges`, `feat_degrees`, `feat_h4_jaccard`, `feat_usdt_temporal`, and `feat_h6_cv` sequentially, dropping intermediates immediately.
- **Outputs:** Routed by `stage_output_dir()` to `outputs/etl/transform/profile/{raw,transformed}/` (`local_wallet_distributions.csv`, `local_feature_nflow.csv`, `local_wallet_histograms.csv`).

---

## 2. L1 Transaction & Hop Cleaning (`clean/`)

Materializes three tables in `transform` without modifying L0:

1. **`transform.clean_tx_conflicts`** (~`3,194` rows): cross-schema inner join on `tx_hash` using `IS DISTINCT FROM` (`2,367` 4-vs-6 decimal USDT rounding, `401` `0.0`-vs-`uint256.max` TRC-20 `Approval` rows).
2. **`transform.clean_transactions`** (`26,189,701` unique `tx_hash` = `26,343,989 - 154,288` overlap): `UNION ALL` with symmetric non-destructive flags (`amount_flag`, `timestamp_flag`, `is_1sun_dust`, `is_trx_4444_artifact`, `is_valid_for_features`), deduped by `ROW_NUMBER()` preferring valid flags then `illicit`.
   - **Why flag, never delete:** `zero_tx_count` is an address-poisoning signal (`15.9%` illicit vs `0.19%` licit), and `78.11%` of `wallet_hops` traverse `< 0.01 TRX` dust.
   - **`4444.444444` TRX artifact:** `1,017,778` `licit`-only rows (`11.22%`) from an upstream `1/0.000225` conversion quirk — flagged via `is_trx_4444_artifact` identically across schemas.
3. **`transform.clean_wallet_hops`** (`6,965,210` rows): left-joins `illicit.wallet_hops` onto `clean_transactions`, tagging `via_tx_status` (`null_hop0`, `missing_tx`, or `amount_flag`) so H5 can run dust/missing-tx sensitivities.

- Run with `SET LOCAL work_mem = '128MB'`. `03_clean_indexes.sql` runs only **after** `CREATE TABLE AS` (partial indexes `WHERE is_valid_for_features` on `from_address`, `to_address`).

---

## 3. L2 Cohort Priority & Hop Nesting (`cohort/`)

Materializes `transform.cohort_wallet` at strict **1-row-per-wallet** grain over `9,876,867` wallets (`9,849,850` deduplicated accounts union + `27,017` hop-only wallets):

- **Pre-aggregate before join:** `hop_agg` aggregates `MIN(hop_level)`, `MAX(hop_level)`, `COUNT(DISTINCT seed_address)`, and `COUNT(*)` before joining to `universe` (prevents fan-out across `1,211,441` multi-hop / `1,249,966` multi-seed wallets).
- **Deterministic `primary_seed_address`:** `ROW_NUMBER() OVER (PARTITION BY wallet_address ORDER BY hop_level ASC, discovered_at ASC NULLS LAST, seed_address ASC) = 1`.
- **Priority (`illicit > suspicious > licit > unlabeled`):** Resolves `1,434,186` overlapping `licit.accounts` and `8,306` blacklisted hop 1–5 wallets using NULL-safe joins / `EXISTS` (never `NOT IN`). Defensive `hop_level = 0` guard keeps seeds out of `suspicious`/`unlabeled`.
- **Reconciled partition:** `17,046` illicit + `3,959,525` suspicious (`3,932,508` in accounts + `27,017` hop-only) + `5,180,495` licit + `719,801` unlabeled = `9,876,867`.
- **Nesting constraint:** `min_hop_level` is `NULL` outside `suspicious` (`chk_cohort_hop_nesting`), preventing crossed `wallet_class × hop` ANOVA.
- **Provenance flags:** `is_contaminated_licit_seed` / `from_contaminated_licit_seed` (`6 / 721` blacklisted licit seeds) and `has_blacklist_timestamp` (`47.52%` of blacklist rows have NULL `blacklisted_utc`).
- Ordered by `(wallet_class, wallet_address)` for free Parquet row-group pruning; `PRIMARY KEY` and `CHECK` constraints created **after** `CREATE TABLE AS`.

---

## 4. L3 Wallet Features & Eligibility (`features/`)

Reads **only L1 and L2** (never L0). Decomposed into 5 sequential SQL steps + 1 streamed Python step:

1. **`01_feat_scalar.sql`:** Counts, volumes, `zero_tx_count`, `first_tx_ts`, H2 `tx_lifetime_days`, H3 `amount_cv_usdt`, and sensitivity columns (`_excl_4444`, `_nodust`). `fee_trx` is excluded (100% zero in `licit` → schema-origin leakage).
2. **`02_feat_degrees_and_h4.sql`:** Deduplicates directed edges (`from_address <> to_address`) once into `_stg_distinct_edges`, computes H3 degrees and H4 `jaccard_index`, then drops the staging table.
3. **`03_feat_usdt_temporal.sql`:** H1 `min_passthrough_sec_usdt` (`ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING`, deterministic `IN` before `OUT`) and H2 `burst_ratio_usdt` / `burst_ratio_usdt_any` (1-hour `RANGE` window).
4. **`04_feat_h6_cv.sql`:** Pre-filters via `EXISTS` to `total_tx_count >= 5` before computing `cv_delta_t_all` and `cv_delta_t_out`.
5. **`06_feat_hold_time.py` (streamed Python exception):** Sequential FIFO/proportional holding-time matcher (`stream_results=True`, one wallet at a time) writing `_stg_feat_hold_time` — impractical as set-based SQL over 26M events.
6. **`05_wallet_features.sql`:** Left-joins all staging tables onto `cohort_wallet` (`9,876,867` exact rows), adds stateless `log1p_*` and explicit `elig_*` flags (never silently drops zeros/NULLs), orders by `(wallet_class, wallet_address)`, adds `PRIMARY KEY (wallet_address)`, and drops `_stg_*`. Stateful scaling (`StandardScaler`, `RobustScaler`, Winsorization) stays in `src/scripts/statistical_learning/` fit on train folds only.

---

## 5. Execution & Verification Runbook

```bash
# Offline tests (zero PostgreSQL writes)
python -m src.scripts.etl.transform.clean.tests.test_clean
python -m src.scripts.etl.transform.cohort.tests.test_cohort
python -m src.scripts.etl.transform.features.tests.test_features
python -m src.scripts.etl.transform.profile.tests.test_compare_stages
python -m src.scripts.etl.transform.profile.tests.test_profile_stage

# Dry-run then execute L1 -> L2 -> L3
python -m src.scripts.etl.transform.clean.main --dry-run
python -m src.scripts.etl.transform.cohort.main --dry-run
python -m src.scripts.etl.transform.features.main --dry-run

# Verify counts -> freeze transformed export -> profile & compare stages
# (SQL check: src/scripts/etl/transform/90_verify_transform_counts.sql)
python -m src.scripts.etl.load.main \
  --schema transform --stage transformed \
  --tables clean_transactions,clean_wallet_hops,cohort_wallet,wallet_features \
  --allow-partial

python -m src.scripts.etl.transform.profile.run_profile --parts stage --stage transformed
python -m src.scripts.etl.transform.profile.compare_stages
```

End-of-project cleanup: run `src/scripts/etl/transform/99_drop_transform_schema.sql` (`DROP SCHEMA IF EXISTS transform CASCADE;`) only after the frozen Parquet snapshot is verified and archived.
