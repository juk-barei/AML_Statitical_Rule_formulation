<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# ETL Load, DuckDB Exports & DS Handoff (`src/scripts/etl/load/`)

`load/main.py` is the designated writer for shared exports (`parquet` + `zstd` canonical; `csv` only for small manifests/dictionaries or serving dumps).

- **Code:** `src/scripts/etl/load/main.py`
- **Web App serving contract:** [`handoff_webapp.md`](handoff_webapp.md)

---

## 1. Why DuckDB Is Used for Export (Not as a Server)

DuckDB is an **embedded, in-process analytical engine** (`duckdb>=2.0.1` pinned in `pyproject.toml`/`uv.lock`). It is not a client-server database and must not replace PostgreSQL for serving.

```text
PostgreSQL
  -> COPY (SELECT ...) TO STDOUT   # server-side stream, explicit columns
  -> temporary CSV on disk         # zero pandas materialization
  -> DuckDB typed read             # explicit schema from information_schema
  -> Parquet + zstd                # canonical portable handoff
  -> DuckDB row-count verification
  -> SHA-256 + manifest.json
```

- **Exact numeric safety:** Unconstrained PostgreSQL `NUMERIC` exceeds DuckDB `DECIMAL(38)`, so `load/main.py` emits `DOUBLE` + `<col>_exact` `VARCHAR`. Use `DOUBLE` for stats/ML; keep `*_exact` for rounding audits only.
- **No `.duckdb` handoff files:** Parquet is the contract; DuckDB is replaceable.
- **Reproducibility:** Pin the whole Python + `uv.lock` + OS environment (not just DuckDB). Never bake `src/.env`, `outputs/`, or `datasets/` into a container image; pass credentials at runtime.
- **Snapshot naming:** `phase<N>_<stage>_<schema>_<UTC>` with `N` from `[tool.capstone].phase` in `pyproject.toml`. `manifest.json` records `snapshot`, `directory`, `phase`, `stage`, `schema`, row counts, and SHA-256 checksums.

---

## 2. DS / Hypothesis Testing Handoff (`phase1_transformed_transform_20261127T224625Z`)

Verify SHA-256 checksums in `manifest.json` before running scripts. Never mix snapshot counts with `datasets/*.csv` or un-deduped L0 tables.

> **`manifest.json` note:** `"partial": true` / `"status": "unknown"` appears on transformed exports only because the `transform` schema has no `_etl_progress` table. All 5 tables are row-complete (`9,876,867` wallets reconciled).

| Layer | File (`*__*.parquet`) | Grain | Rows | Size | Purpose |
| --- | --- | --- | ---: | ---: | --- |
| L1 | `clean_transactions.parquet` | 1 row / `tx_hash` | `26,189,701` | `2.65 GB` | Full clean+flagged TRX/USDT ledger (`is_valid_for_features = TRUE` → `26,094,208` rows). |
| L1 | `clean_tx_conflicts.parquet` | 1 row / conflicting `tx_hash` | `3,194` | `386 KB` | Cross-schema field mismatch audit (`illicit` wins). |
| L1 | `clean_wallet_hops.parquet` | 1 row / `hop_id` | `6,965,210` | `642 MB` | Hop graph annotated with `via_tx_status` (`dust` `5.44M`, `ok` `1.40M`, `missing_tx` `107k`). |
| L2 | `cohort_wallet.parquet` | 1 row / `wallet_address` | `9,876,867` | `261 MB` | 4-arm partition (`17,046` illicit / `3,959,525` suspicious / `5,180,495` licit / `719,801` unlabeled) + `primary_seed_address`. |
| L3 | `wallet_features.parquet` | 1 row / `wallet_address` | `9,876,867` | `632 MB` | `H1`–`H6` features, stateless `log1p_*`, sensitivity variants (`_excl_4444`, `_nodust`), `elig_*`, and 15 `*_exact` cols. |

### Query & Memory Rules
- **Default path — DuckDB directly over Parquet** (no DB indexes needed; files are sorted by `(wallet_class, wallet_address)` for row-group pruning):
  ```python
  import duckdb
  con = duckdb.connect()
  con.execute("SET memory_limit = '8GB'; SET temp_directory = '/tmp/duckdb_spill'; SET threads = 4;")
  ```
- Never load full L1 or full `9.88M`-row tables into pandas; filter/aggregate/sample in SQL first.

### Mandatory Guardrails (Inference & ML Anti-Leakage)
1. **Clean independent contrast:** `illicit` (`17,046`) vs `licit` (`5,180,495`). Never pool `unlabeled` into `licit`.
2. **`suspicious` is graph-derived:** Non-parametric tests do not fix dependence — use seed-cluster bootstrap/permutation (`primary_seed_address`).
3. **Hop nesting:** `min_hop_level` is `NULL` outside `suspicious`; never fit crossed `wallet_class × hop` ANOVA.
4. **Always report exact `n_eligible` and effect sizes** — never impute `NULL` eligibility as `0`.
5. **Drop leakage columns before fitting ML `X`:** `in_accounts_table`, `in_illicit_accounts`, `in_licit_accounts`, `is_licit_seed`, `is_contaminated_licit_seed`, `from_contaminated_licit_seed`, `has_blacklist_timestamp`, `blacklisted_utc`, `min_hop_level`, `max_hop_level`, `seed_count`, `hop_row_count`, `primary_seed_address` (use **only** as `groups=` for `StratifiedGroupKFold`), raw `trx_tx_count`/`trx_volume` (prefer `*_excl_4444`), and `*_exact`. `fee_trx` is banned (100% zero in `licit`).
6. **Fit stateful scalers strictly on train folds** inside `src/scripts/statistical_learning/`.
