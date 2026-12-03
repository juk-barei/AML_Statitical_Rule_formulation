# EDA — exploratory data analysis
<!-- Last updated: 2026-11-29 | Edit count: 3 -->

Code for data-science exploration and presentation plots. Follows the Lecture 02
structure in `docs/external_resources/Lecture_02_Exploratory Data Analysis_v1.pdf`,
which covers steps 1–3 of the 8-step workflow in `tasks/hypothesis_testing/`.

Data rules (read-only mirror, SQL/DuckDB-first access, wallet-level sampling,
4-arm cohort priority, n-flow) are in [`AGENTS.md`](../../../AGENTS.md). This
README covers how the EDA package is organised.

## Module & notebook contract

Write every plot and table as a **reusable module function** under
`src/scripts/eda/<section>/`, not inline notebook code:

- one function per plot returning `(fig, axes, summary_df)` with optional `out_path: Path | None = None`;
- aggregate or stratify-sample inside DuckDB SQL over frozen transformed Parquet — never load `accounts`, `transactions`, or `wallet_hops` wholesale into pandas;
- print the numbers the plot supports and stamp `stage`, `snapshot_id`, exact denominator, and `is_partial` on every figure;
- notebooks in `src/notebooks/` mirror these directory names (`Profile` → `Univariate` → `Bivariate` → `Multivariate` → `Additional`), import module functions, display inline in JupyterLab, and toggle `export=True` via `_shared.export.export_eda_plot()` to write paired `.png` + `.csv` outputs.

## Shared seam (`src/scripts/config.py` + `_shared/`)

Pure stdlib paths (`ROOT`, `LOAD_EXPORT_DIR`, `PROFILING_OUTPUT_DIR`, `EDA_OUTPUT_DIR`)
and cross-area domain constants (`COHORT_ORDER`, `HOP_LEVELS`, `RULE_THRESHOLDS`,
`BANNED_ANALYSIS_COLUMNS`, `DEFAULT_WALLET_SAMPLE_ROWS`, `MAX_WALLET_SAMPLE_ROWS`)
live in [`src/scripts/config.py`](../config.py) with zero heavy imports. EDA
runtime machinery that imports `matplotlib`, `duckdb`, or `pandas` lives in `_shared/`:

| Module | Role |
| --- | --- |
| `_shared/style.py` | Canonical 4-cohort palette, hop ramp, matplotlib theme, figure stamping, and paired PNG+CSV writer (consumes `COHORT_ORDER`, `HOP_LEVELS`, `RULE_THRESHOLDS` from `config.py`) |
| `_shared/export.py` | Section output router (`resolve_eda_section_output_dir`), uniform JupyterLab/CLI export wrapper (`export_eda_plot`), and `manifest.json` writer |
| `_shared/snapshot_io.py` | Read-only DuckDB loader for frozen transformed Parquet snapshots (`load_transformed_snapshot`, `query_full_frame`) and deterministic seeded wallet-stratified sampler (`sample_wallets_stratified` with `illicit` census + exact `N_h / n_h` weights) |

## Order ("Hedgehog" layout)

| Step | Section (`src/scripts/eda/`) | Lecture 02 scope | Output folder (`outputs/eda/`) |
| --- | --- | --- | --- |
| 1 | `profile/` | Data types, chart map, ETL profile diagnostics (`raw`, `transformed`, `compare`, and `overview.py` side-by-side pairs) | `outputs/eda/profile/` |
| 2–3 | `univariate/` | Univariate numerical (hist/KDE/box/time-series + rule thresholds) and univariate categorical | `outputs/eda/univariate/` |
| 4–6 | `bivariate/` | Numerical–numerical, numerical–categorical (4-arm comparison + nested `suspicious` hop 1–5), categorical–categorical | `outputs/eda/bivariate/` |
| 7 | `multivariate/` | Exploratory multivariate preview (pair plot, correlation heatmap, bubble/multi-arm time-series; no PCA/clustering) | `outputs/eda/multivariate/` |
| Extra | `additional/` | Rule threshold sweeps, H2/H4/H6 sensitivities (no-dust TRX, `ge5` vs `any_usdt`, `all` vs `out`, TRX `4444`/dust), activity-band stratification, n-flow reconciliation | `outputs/eda/additional/` |

## Input

- **`profile/`:** compact pre-aggregated ETL profile CSVs under `outputs/etl/transform/profile/{raw,transformed}/` (`local_*.csv`).
- **`univariate/`, `bivariate/`, `multivariate/`, `additional/`:** frozen transformed Parquet snapshot under `outputs/etl/load/phase<N>_transformed_<schema>_<UTC>/` (currently `phase1_transformed_transform_20261127T224625Z`) queried read-only via DuckDB through `_shared/snapshot_io.py`.

## Output

`outputs/eda/{profile,univariate,bivariate,multivariate,additional}/`. Every figure ships beside its supporting CSV and a section `manifest.json`, stating snapshot, arm, and exact denominator.

## Tests

```bash
python -m unittest src.scripts.eda._shared.tests.test_shared
python -m unittest src.scripts.eda.profile.tests.test_eda_profile
```
