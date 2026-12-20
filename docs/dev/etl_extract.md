<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# ETL Extract (`src/scripts/etl/extract/`)

`extract/main.py` is the **only writer** of the local L0 mirror (`illicit.*`, `licit.*`). Outside `extract/main.py`, L0 is strictly read-only.

- **Code:** `src/scripts/etl/extract/{main.py,parquet_source.py,verify_ingestion.py}`
- **Contract:** [`src/scripts/etl/README.md`](../../src/scripts/etl/README.md)

---

## 1. Parquet Source Adapter (`parquet_source.py`)

Single entry point: `run_parquet_ingest(args) -> int`. Keeps Parquet ingestion separate from the online PostgreSQL worker pool because a local Parquet file needs no server, shards, or pandas DataFrames.

### Mechanism
1. **Manifest authority:** `manifest.json` must declare `format: parquet`, schema, snapshot id, and per-table file name, row count, column order, SHA-256, and status.
2. **Absolute path only:** `--parq-source-path` rejects relative paths.
3. **Three pre-write gates:** SHA-256 matches manifest (`--parq-skip-hash` skips only the hash), DuckDB `DESCRIBE` column list/order matches manifest, and row count/status are recorded.
4. **Explicit type mapping:** Allow-listed DuckDB → PostgreSQL types; unknown types fail instead of defaulting to `TEXT`.
5. **`*_exact` reconstruction:** Unconstrained PostgreSQL `NUMERIC` is exported as `DOUBLE` + `<name>_exact` `VARCHAR` (DuckDB `DECIMAL` caps at 38 digits). The loader drops `DOUBLE`, recreates `NUMERIC`, and copies the exact text back.
6. **Streamed `COPY`:** DuckDB `fetchmany(batch_size)` → CSV buffer → `psycopg` `COPY FROM STDIN` (`memory_limit=1GB`, 2 threads, temp spill). No pandas DataFrame or full-table `fetchall`.
7. **Unified bookkeeping:** Emits `ShardTask` rows into the same `seed_progress` / `write_progress` / `build_ingestion_report` / `finish_run` contract used by online DB ingestion.
8. **Quarantined failure:** Failed tables are truncated, marked `failed`, and reloaded from scratch on `--resume`.

### Limits
- Single-process, table-at-a-time; `\N` is the NULL marker.
- Cannot reconstruct `hex_address`, `_etl_*`, or `pipeline_crawl_state` (raw exports exclude them).
- `--parq-allow-schema-mismatch` is a test-only escape hatch — never use for handoffs.

### Verification
```bash
python -m src.scripts.etl.extract.main \
  --source parquet --parq-source-path /abs/path/to/phase1_raw_illicit_<UTC> \
  --schema illicit --dry-run

python -m src.scripts.etl.extract.tests.validate_parquet_source
python -m src.scripts.etl.extract.tests.validate_ingest_args
python -m src.scripts.etl.extract.verify_ingestion --schema illicit
```

---

## 2. Online DB Process Model & Connection Contention

When ingesting from a remote PostgreSQL source (parent + up to `MAX_WORKERS = 5` worker processes):

- **Parent:** 1 source + 1 local metadata engine (`pool_size=1`), disposed before forking workers; 1 local poll engine checking progress every 5 s.
- **Per worker:** 1 remote connection (`REPEATABLE READ`, held per shard across 50k-row batches) + 2 local connections (`COPY` stream + progress writes).
- **Peak sockets at `--pos-workers 5`:** ~5 remote + 11 local. Separate profiler scripts do **not** share connections with ETL — they compete on network, remote disk/CPU, and `max_connections`.
- **Operational advice:** Lower `--pos-workers` or profile first and ingest second on connection-limited remotes. Long `REPEATABLE READ` shards pin remote snapshots and delay vacuum; `LIMIT ... OFFSET` scans grow linearly with offset.

```bash
ss -tnp | grep ':5432'
psql -c "SELECT usename, state, count(*) FROM pg_stat_activity GROUP BY 1,2"
```
