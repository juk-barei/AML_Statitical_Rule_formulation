# Data and Statistical Analysis for Rule formulation for AML in Crypto
<!-- Last updated: 2026-12-02 | Edit count: 4 -->

> **Contributors & AI Agents:** Read [`AGENTS.md`](AGENTS.md) (project contract) and [`docs/dev/ARCHITECTURE.md`](docs/dev/ARCHITECTURE.md) before making changes.

Phase 1 tests whether rule-derived features separate illicit from licit crypto
wallets. Active hypotheses are **H2, H4, H6**; **H1, H3, H5** are deferred.
## Prerequisites

You can adopt the project to your development workflow. As of mine, I use `uv` as the package manager. Here is the list of prerequisites:

- `uv`: [install here only if you want](https://docs.astral.sh/uv/getting-started/installation/)
- minimum `python-version`: 3.14

## QuickStart

Run everything from the repo root (`data_analysis`).

1. Sync the packages:

   ```bash
   uv sync
   ```

2. Install the project in editable mode:

   ```bash
   uv pip install -e .
   ```

   This registers `src` as an importable package in `.venv`, so modules run as
   `python -m src.scripts...` from any working directory. The layout relies on
   `src/__init__.py` and `src/scripts/__init__.py`; do not rename or delete them.

3. Create `src/.env` from `src/.env.example` and fill in the database
   connection variables. `src/.env.example` is the variable contract; never
   commit or print `src/.env`.

4. Check where ingestion stands:

   ```bash
   python -m src.scripts.etl.extract.main --status
   ```

   Ingestion and export rules are in [`src/scripts/etl/README.md`](src/scripts/etl/README.md).

5. Run the unified pipeline from `main.py` (outputs are gitignored and regenerated under `outputs/`):

   ```bash
   # Default: EDA -> Hypothesis Testing (before & after resampling) -> Statistical Learning (HT-weighted capped mode)
   python main.py --mode capped

   # Full-frame (requires ~23 GB RAM; keeps 2D CEM for after_resampling)
   python main.py --mode full

   # Fresh environment without a frozen Parquet snapshot: run ETL first
   python main.py --include-etl --mode full
   ```

   Every stage/module (`src/scripts/eda/*/main.py`, `src/scripts/hypothesis_testing/{h2,h4,h6}/main.py`, `src/scripts/statistical_learning/main.py`) also remains runnable standalone with `--mode` / `--sampler`.

## Into development of this project? Start here:
- [`docs/dev/ARCHITECTURE.md`](docs/dev/ARCHITECTURE.md): organization of this project.
- [`AGENTS.md`](AGENTS.md): project contract: data authority, cohort definitions, inference rules, workflow, output layout. Read this first.
- [`src/scripts/README.md`](src/scripts/README.md): code index: module areas, shared helpers, writer rule.
- [`tasks/hypothesis_testing/README.md`](tasks/hypothesis_testing/README.md): the live 8-step ANOVA tracker for H2/H4/H6.
- [`tasks/etl/README.md`](tasks/etl/README.md): the shared data gate every hypothesis depends on.

## Team Handoff & Updates

- **For the Data Engineering Team (Online DB Update):** [`docs/dev/etl/extract/online-db-data-engineering-feedback.md`](docs/dev/etl/extract/online-db-data-engineering-feedback.md): verified upstream ingestion bugs (`4444.444444` TRX conversion artifact, TRC-20 `Approval` sentinels, pre-mainnet timestamps, asymmetric `fee_trx`, cross-schema `tx_hash` conflicts), unused tables/columns to drop (`hex_address`, `pipeline_crawl_state`, 96–100% NULL account timestamps), 1-SUN dust hop-crawl fixes, and pre-freeze SQL verification checks.
- **For the Hypothesis Testing & Data Science Team (`H1`–`H6` / ML):** [`docs/dev/etl/load/handoff-ds-hypothesis-team.md`](docs/dev/etl/load/handoff-ds-hypothesis-team.md): frozen transformed Parquet inventory, DuckDB query patterns, `H1`–`H6` readiness, and anti-leakage guardrails.
- **For the Web Application Team (`wallet_serving`):** [`docs/dev/etl/load/handoff-webapp-team.md`](docs/dev/etl/load/handoff-webapp-team.md): `wallet_serving` schema, post-COPY indexing contract, and `S1`–`S6` API mapping.

## LICENSE
The Repository is under the MIT LICENSE.

## Author: Layhok Leng
