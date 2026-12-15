# Data and Statistical Analysis for Rule formulation for AML in Crypto
<!-- Last updated: 2026-12-15 | Edit count: 6 -->
## Description
Formulate rules by testing whether rule-derived features separate illicit from licit crypto wallets. **H2, H4, H6** are for Hok; and  **H1, H3, H5** are for Hong.

> **Contributors & AI Agents:** Read [`AGENTS.md`](AGENTS.md) (project contract) and [`docs/dev/ARCHITECTURE.md`](docs/dev/ARCHITECTURE.md) before making changes.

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

3. Initialize your local username (saved to gitignored `.user_config.toml` for user-scoped outputs):

   ```bash
   uv run init-env
   ```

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
4. Run the unified pipeline from `main.py` (`--stages ht` automatically refreshes `after_resampling/shared/` via `run_resampling_pipeline()` before running H2/H4/H6; pass `--include-etl` to extract `illicit` & `licit` from `online_db`, run `clean`/`cohort`/`features`, and export `--schema transform --stage transformed`)

   ```bash
   # Start from EDA (no ETL) -> Hypothesis Testing (before & after resampling) -> Statistical Learning

   # 1.1. Default (if available compute is limited):
   python main.py --mode capped

   # 1.2. Full-frame (for high compute, keeps 2D CEM for after_resampling):
   python main.py --mode full

   # 1.3. Parallel ML CV + benchmark recording options (see src/scripts/benchmark/README.md):
   python main.py --mode full --n-jobs max --stl-mode ml --benchmark_report True

   # 1.4. Overwrite prior user artifacts & mark matching CSV rows as overwritten:
   python main.py --mode capped --overwrite True
   ```

   - **Overwrite vs. Append (default):** By default (without `--overwrite`), non-appendable artifacts (PNG, PDF, JSON, MD) are written as new timestamped files alongside old ones, and appendable CSVs append new rows (`overwritten=False`). With `--overwrite`, prior `*_<username>_<name>.<ext>` artifacts for your user are deleted before writing the new timestamped file, and matching prior rows in appendable CSVs are marked `overwritten=True`.
   - **Generated plot images are gitignored (`outputs/**/*.png`, `outputs/**/*.pdf`):** Only tabular CSV/JSON/MD outputs are tracked to keep the repository lightweight. Regenerate all analytical and publication figures locally with:
     - `python main.py --mode capped` (or `--mode full`) — regenerates `eda/{univariate,bivariate,multivariate,additional}`, `hypothesis_testing/`, `statistical_learning/`, `viz/`, and single-mode `benchmark/` plots.
     - `python main.py --stages viz --overwrite` (or `python -m src.scripts.viz.main --mode all --overwrite`) — regenerates `outputs/viz/{audit,publication}/` directly from tracked CSVs.
     - `python -m src.scripts.benchmark.main` — regenerates multi-mode `outputs/benchmark/plots/*_compare.png`.
     - `python -m src.scripts.eda.profile.main` — regenerates `outputs/eda/profile/` figures (requires local DB / profiling inputs).
   - **Check module options:** Run `python main.py --help` (or `python -m <module> --help`) to see all available flags before running a script.

## DEP, WA, or reviewer setup.
- **For DEP team or reviewers**, the full stack from scratch(from online db) can be run from [`docs/dev/DEP_guides.md`](docs/dev/DEP_guides.md).
- **For WA team**: use [`docs/dev/WA_guides.md`](docs/dev/WA_guides.md).

## Into development of this project? Start here:
- [`docs/dev/ARCHITECTURE.md`](docs/dev/ARCHITECTURE.md): organization of this project.
- [`AGENTS.md`](AGENTS.md): project contract: data authority, cohort definitions, inference rules, workflow, output layout. Read this first.
- [`src/scripts/README.md`](src/scripts/README.md): code index: module areas, shared helpers, writer rule.
- [`GLOSSARY.md`](./docs/context/GLOSSARY.md): Terminologies used in this repository.
- [`Benchmark_performance`](./src/scripts/benchmark/README.md): Run benchmarking comparison produced from performance tracking json file produced from running `main.py` at the root of this project. Notable flag for this module is `--compare`.
- [`scrum.md`](./docs/scrum.md): how we create our scrum project management for github project, how to create issue correctly. 
## LICENSE
The Repository is under the MIT LICENSE.

## Author: Layhok Leng
