# Data and Statistical Analysis for AML Rule Formulation in Cryptocurrency
<!-- Last updated: 2026-12-20 | Edit count: 7 -->

[![CI](https://github.com/juk-barei/AML_Statitical_Rule_formulation/actions/workflows/ci.yml/badge.svg)](https://github.com/juk-barei/AML_Statitical_Rule_formulation/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-%3E%3D3.14-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

## Overview

This repository provides the end-to-end data engineering, exploratory data analysis, hypothesis testing, and statistical learning pipeline for formulating anti-money laundering (AML) detection rules on USDT wallets in TRON chain. Research hypotheses are partitioned by owner:

| Owner | Hypotheses |
| --- | --- |
| Hong | **H1, H3, H5** |
| Hok | **H2, H4, H6** |

> **Note for Contributors & AI Agents:** Review [`AGENTS.md`](AGENTS.md) (project contract) and [`docs/dev/README.md`](docs/dev/README.md) prior to modifying code or documentation.

## Prerequisites

- **Python:** `>= 3.14`
- **Package manager:** [`uv`](https://docs.astral.sh/uv/getting-started/installation/) (recommended; standard virtual environments are also compatible)

## Quick Start

Execute all commands below from the repository root (`data_analysis`).

### 1. Install Dependencies

Synchronize locked dependencies and install the package in editable mode:

```bash
uv sync
uv pip install -e .
```

### 2. Configure Local User Scope

Initialize your local username (persisted to the gitignored `.user_config.toml`) for user-scoped output naming:

```bash
uv run init-env
```

### 3. Stage Provided Data Artifacts

Place the author-provided data exports into their default input directories. This enables running the analysis pipeline without connecting to the upstream database or re-running ETL.

| Artifact | Target Directory |
| --- | --- |
| Transformed Parquet snapshot (`phase1_transformed_*`) | `outputs/etl/load/` |
| Resampled cohort export (`shared/` containing `matched_cohort.parquet`, `sampling_manifest.json`, and `nflow.csv`) | `outputs/hypothesis_testing/after_resampling/shared/` |

If the exports are distributed as `.zip` archives:

**Linux / macOS:**

```bash
mkdir -p outputs/etl/load outputs/hypothesis_testing/after_resampling/shared
unzip -q path/to/phase1_transformed_snapshot.zip -d outputs/etl/load/
unzip -q path/to/after_resampling_shared.zip -d outputs/hypothesis_testing/after_resampling/shared/
```

**Windows (PowerShell):**

```powershell
New-Item -ItemType Directory -Force -Path outputs/etl/load, outputs/hypothesis_testing/after_resampling/shared | Out-Null
Expand-Archive -Path path\to\phase1_transformed_snapshot.zip -DestinationPath outputs/etl/load/ -Force
Expand-Archive -Path path\to\after_resampling_shared.zip -DestinationPath outputs/hypothesis_testing/after_resampling/shared/ -Force
```

### 4. Execute the Pipeline

Run the unified entry point `main.py`. Passing `--stages ht` automatically refreshes `after_resampling/shared/` via `run_resampling_pipeline()` before running H2, H4, and H6. Pass `--include-etl` to extract `illicit` and `licit` schemas from `online_db`, execute `clean`/`cohort`/`features`, and export with `--schema transform --stage transformed`.

```bash
# Default pipeline (EDA -> Hypothesis Testing [before & after resampling] -> Statistical Learning)

# Capped mode (recommended for constrained compute environments):
python main.py --mode capped

# Full-frame mode (for high-compute environments; retains 2D CEM for after_resampling):
python main.py --mode full

# Parallel ML cross-validation with benchmark reporting (see src/scripts/benchmark/README.md):
python main.py --mode full --n-jobs max --stl-mode ml --benchmark_report True

# Overwrite prior user artifacts and mark matching CSV rows as overwritten:
python main.py --mode capped --overwrite True
```

Inspect all available CLI flags before running any entry point:

```bash
python main.py --help
python -m <module> --help
```

### Output Behavior & Figure Regeneration

- **Append vs. Overwrite:** By default (without `--overwrite`), non-appendable artifacts (`.png`, `.pdf`, `.json`, `.md`) are written as new timestamped files alongside existing ones, and appendable CSVs receive new rows with `overwritten=False`. With `--overwrite`, prior `*_<username>_<name>.<ext>` artifacts belonging to your user are removed before writing the replacement file, and matching prior CSV rows are marked `overwritten=True`.
- **Plot Artifacts:** Generated images (`outputs/**/*.png`, `outputs/**/*.pdf`) are gitignored to keep the repository lightweight; only tabular CSV, JSON, and Markdown outputs are tracked. Regenerate figures locally with:
  - `python main.py --mode capped` (or `--mode full`) — regenerates `eda/{univariate,bivariate,multivariate,additional}`, `hypothesis_testing/`, `statistical_learning/`, `viz/`, and single-mode `benchmark/` figures.
  - `python main.py --stages viz --overwrite` (or `python -m src.scripts.viz.main --mode all --overwrite`) — regenerates `outputs/viz/{engineering,internal}/` directly from tracked CSVs.
  - `python -m src.scripts.benchmark.main` — regenerates multi-mode `outputs/benchmark/plots/*_compare.png`.
  - `python -m src.scripts.eda.profile.main` — regenerates `outputs/eda/profile/` figures (requires local database / profiling inputs).

## Team & Reviewer Setup

- **DEP Team & Reviewers:** Full end-to-end setup from the online database is documented in [`docs/dev/team_guides.md`](docs/dev/team_guides.md).
- **WA Team:** Refer to [`docs/dev/team_guides.md`](docs/dev/team_guides.md) and [`docs/dev/handoff_webapp.md`](docs/dev/handoff_webapp.md).

## Documentation

| Resource | Description |
| --- | --- |
| [`AGENTS.md`](AGENTS.md) | Project contract covering data authority, cohort definitions, inference rules, workflow, and output layout. |
| [`docs/dev/README.md`](docs/dev/README.md) | Technical documentation index and organization. |
| [`src/scripts/README.md`](src/scripts/README.md) | Codebase index: module areas, shared helpers, and writer conventions. |
| [`docs/context/GLOSSARY.md`](docs/context/GLOSSARY.md) | Canonical terminology used across this repository. |
| [`src/scripts/benchmark/README.md`](src/scripts/benchmark/README.md) | Performance benchmarking comparison workflow (`--compare`) using JSON traces generated by `main.py`. |

## License

This project is licensed under the [MIT License](LICENSE).

## Author

Layhok Leng
