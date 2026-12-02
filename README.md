# Data and Statistical Analysis for Rule formulation for AML in Crypto
<!-- Last updated: 2026-12-02 | Edit count: 4 -->

> **Contributors & AI Agents:** Read [`AGENTS.md`](AGENTS.md) (project contract) and [`docs/dev/ARCHITECTURE.md`](docs/dev/ARCHITECTURE.md) before making changes.

Formulate rules by testing whether rule-derived features separate illicit from licit crypto wallets. **H2, H4, H6** are for Hok; and  **H1, H3, H5** are for Hong.

## Prerequisites

You can adopt the project to your development workflow. As of mine, I use `uv` as the package manager. Here is the list of prerequisites:

- `uv`: [install here only if you want](https://docs.astral.sh/uv/getting-started/installation/)
- minimum `python-version`: 3.14

## QuickStart (for new comers and DPA teammate)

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

3. Place the author-provided data folders into the default directories the
   pipeline reads from (no online DB or ETL run required):

   - **Transformed Parquet snapshot** (`phase1_transformed_*` folder) -> `outputs/etl/load/`
   - **Resampled cohort export** (`shared/` folder containing `matched_cohort.parquet`, `sampling_manifest.json`, and `nflow.csv`) -> `outputs/hypothesis_testing/after_resampling/shared/`

   **Linux / macOS:**
   Given you download the folder and got zip format downloaded to your laptop:
   ```bash
   mkdir -p outputs/etl/load outputs/hypothesis_testing/after_resampling/shared
   unzip -q path/to/phase1_transformed_snapshot.zip -d outputs/etl/load/
   unzip -q path/to/after_resampling_shared.zip -d outputs/hypothesis_testing/after_resampling/shared/
   ```
   **Windows (PowerShell):**
   Given you download the folder and got zip format downloaded to your laptop:

   ```powershell
   New-Item -ItemType Directory -Force -Path outputs/etl/load, outputs/hypothesis_testing/after_resampling/shared | Out-Null
   Expand-Archive -Path path\to\phase1_transformed_snapshot.zip -DestinationPath outputs/etl/load/ -Force
   Expand-Archive -Path path\to\after_resampling_shared.zip -DestinationPath outputs/hypothesis_testing/after_resampling/shared/ -Force
   ```
4. Run the unified pipeline from `main.py` (outputs are gitignored and regenerated under `outputs/`):

   ```bash
   # Start from EDA (no ETL) -> Hypothesis Testing (before & after resampling) -> Statistical Learning

   # 1.1. Default (if available compute is limited):
   python main.py --mode capped

   # 1.2. Full-frame (for high compute (16 GB RAM+), keeps 2D CEM for after_resampling):
   python main.py --mode full
   ```

   Every stage/module (`src/scripts/eda/*/main.py`, `src/scripts/hypothesis_testing/{h2,h4,h6}/main.py`, `src/scripts/statistical_learning/main.py`) also remains runnable standalone with `--mode` / `--sampler`.

   > **Running from the online DB / ETL?** If you are on the DEP team or reviewing the full stack from scratch, follow [`docs/dev/DEP_guides.md`](docs/dev/DEP_guides.md).

## Into development of this project? Start here:
- [`docs/dev/ARCHITECTURE.md`](docs/dev/ARCHITECTURE.md): organization of this project.
- [`AGENTS.md`](AGENTS.md): project contract: data authority, cohort definitions, inference rules, workflow, output layout. Read this first.
- [`src/scripts/README.md`](src/scripts/README.md): code index: module areas, shared helpers, writer rule.
- [`tasks/hypothesis_testing/README.md`](tasks/hypothesis_testing/README.md): the live 8-step ANOVA tracker for H2/H4/H6.
- [`tasks/etl/README.md`](tasks/etl/README.md): the shared data gate every hypothesis depends on.
- [`docs/dev/DEP_guides.md`](docs/dev/DEP_guides.md): Data Engineering & Pipeline (DEP) team setup, online DB ETL guide, and handoff notes.
- [`docs/dev/WA_guides.md`](docs/dev/WA_guides.md): Web Application (WA) team setup, `wallet_serving` contract, and handoff notes.

## LICENSE
The Repository is under the MIT LICENSE.

## Author: Layhok Leng
