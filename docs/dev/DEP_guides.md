# DEP Team Guide & Full-Stack ETL Setup (Online DB -> Downstream Pipeline)

Use this guide if you are on the Data Engineering & Pipeline (DEP) team or a reviewer who wants to run the entire stack from the online database instead of using the pre-exported Parquet and resampling folders.

> **Newcomers:** If you just want to run EDA, Hypothesis Testing, and Statistical Learning from the author-provided exports, use the default QuickStart in [`README.md`](../../README.md).

## Prerequisites

Run everything from `dev/data_analysis`:

1. Sync the packages and install the project in editable mode (if not already done):

   ```bash
   uv sync
   uv pip install -e .
   ```

## Configure Online DB & Run ETL

1. Create `src/.env` from `src/.env.example` and fill in the database connection variables. `src/.env.example` is the variable contract; never commit or print `src/.env`.

2. Check where ingestion stands:

   ```bash
   python -m src.scripts.etl.extract.main --status
   ```

   Ingestion and export rules are in [`src/scripts/etl/README.md`](../../src/scripts/etl/README.md).

3. Run the full pipeline starting from ETL (extracts `illicit` and `licit` schemas with `--resume`, transforms `clean`/`cohort`/`features`, exports `transform --stage transformed`, and runs EDA, Resampling + Hypothesis Testing, and Statistical Learning):

   ```bash
   python main.py --include-etl --mode full
   ```

   Use `--mode capped` instead of `--mode full` if available compute is limited.

## DEP Handoff & Upstream References

- **Online DB Data Engineering Feedback:** [`docs/dev/etl/extract/online-db-data-engineering-feedback.md`](etl/extract/online-db-data-engineering-feedback.md) — verified upstream ingestion bugs (`4444.444444` TRX conversion artifact, TRC-20 `Approval` sentinels, pre-mainnet timestamps, asymmetric `fee_trx`, cross-schema `tx_hash` conflicts), unused tables/columns to drop (`hex_address`, `pipeline_crawl_state`, 96–100% NULL account timestamps), 1-SUN dust hop-crawl fixes, and pre-freeze SQL verification checks.
- **DS / Hypothesis Testing Handoff (`H1`–`H6` / ML):** [`docs/dev/etl/load/handoff-ds-hypothesis-team.md`](etl/load/handoff-ds-hypothesis-team.md) — frozen transformed Parquet inventory, DuckDB query patterns, `H1`–`H6` readiness, and anti-leakage guardrails.
