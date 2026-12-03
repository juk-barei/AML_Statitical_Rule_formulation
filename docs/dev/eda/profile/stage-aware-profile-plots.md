# Stage-Aware EDA Profile Plotting Mechanism
<!-- Last updated: 2026-11-28 | Edit count: 3 -->

Explains how `src/scripts/eda/profile/` renders reproducible profiling figures
across `raw`, `transformed`, and `compare` stages without reading raw mirror
tables into memory.

## Scenario: why EDA profile plots consume ETL CSVs, not raw tables

Scanning `15.0M` illicit transactions and `11.3M` licit transactions inside a
plotting script couples visual iteration to multi-minute SQL/Parquet scans and
risks accidental pandas OOMs. Worse, if raw and transformed plots compute their
own ad-hoc aggregations, a chart can silently drift from the frozen ETL
denominators reported in `outputs/etl/transform/profile/`.

Instead, `etl/transform/profile` computes full-frame aggregates once per stage
and writes compact CSVs (`<100 KB` each). `eda/profile` treats those CSVs as
its sole read-only input.

## Data path & stage routing

```text
outputs/etl/transform/profile/
  ├── raw/*.csv          ──┐
  └── transformed/*.csv  ──┴─▶ ProfileBundle (io.py)
                                 ├─▶ --stage raw              ─▶ outputs/eda/profile/raw/{01..11}.{png,csv} + manifest.json
                                 ├─▶ --stage transformed      ─▶ outputs/eda/profile/transformed/{01..11}.{png,csv} + manifest.json
                                 ├─▶ --stage compare          ─▶ outputs/eda/profile/compare/12_*.{png,csv} + manifest.json
                                 └─▶ profile.overview         ─▶ outputs/eda/profile/compare/overview/{01..11}_*_side_by_side.{png,csv} + manifest.json
```

### Schema routing & graceful degradation on `transformed`

The `raw` stage consumes `illicit`/`licit` mirror audits (`local_{illicit,licit}_{db_overview,columns}.csv`,
`local_quality.csv`, `local_nflow.csv`) plus DuckDB stage profiles
(`local_wallet_distributions.csv`, `local_wallet_histograms.csv`,
`local_sampling_frame.csv`, `local_pretransform_cleaning.csv`). When
`profile_stage.py --stage transformed` runs over frozen transformed Parquet
snapshots, it emits `local_transform_{db_overview,columns}.csv` alongside
post-L1 `local_pretransform_cleaning.csv` and L2/L3 cohort and feature CSVs so
all 11 stage figures (`01`–`11`) and Plot `12`'s *Cleaning Flag Reduction* panel
render without a live PostgreSQL mirror.

`ProfileBundle` tracks `loaded_tables` and `missing_tables`. Each plot spec in
`main.py` checks `_can_run_plot(bundle, ...)` before rendering:
- Available plots render normally (routing `transform_db_overview` / `transform_columns`
  automatically for Plots `01`–`02`) and record their artifact in `manifest.json`.
- Unavailable optional plots are recorded under `manifest.json["skipped"]`
  with the missing table keys instead of aborting the stage run.

### Mixed-snapshot refusal in `compare` mode

Per [`docs/dev/software_concepts/03-profiling-and-comparison.md`](../../software_concepts/03-profiling-and-comparison.md),
`validate_compare_compatibility()` refuses to render Plot 12 if `raw` and
`transformed` come from incompatible snapshot phases (for example, `phase1_raw_*`
vs `phase2_transformed_*`). Passing `--allow-cross-snapshot` overrides the gate
only when an explicit cross-phase diagnostic is requested.

### Shared engine between CLI and Jupyter notebooks

Every plotting function has the signature:

```python
plot_*(bundle, *, out_path: Path | None = None, verbose: bool = True) -> tuple[Figure, Axes | np.ndarray, pd.DataFrame]
```

- **Headless CLI** (`python -m src.scripts.eda.profile.main --stage raw`): saves
  each figure PNG alongside its exact supporting CSV (`05_cohort_composition_nflow.png`
  + `.csv`) and closes the figure to keep RSS flat.
- **Notebooks** (`src/notebooks/`): call any `plot_*` function directly (or wrap
  it with `export_profile_plot(..., export=EXPORT_PLOTS)`) to display inline in
  JupyterLab **and** optionally export paired `.png` + `.csv` artifacts to the
  canonical `outputs/eda/profile/<stage>/` directory without duplicating plotting
  code.

### Side-by-side `Raw | Transformed` overview (`overview.py`)

Plot 12 (`plots_compare.py`) summarizes deltas across features, but reviewers
often need to inspect the **same** diagnostic plot (e.g., Plot 05 cohort n-flow
or Plot 08 eligibility heatmap) for `raw` and `transformed` side by side without
flipping between folders.

`overview.py` reuses `STAGE_PLOT_SPECS` as its single source of truth:
1. Validates snapshot-family parity via `validate_compare_compatibility()` and
   checks `_can_run_plot()` on both bundles.
2. Invokes the existing `plot_*` function on `raw_bundle` and `transformed_bundle`,
   rasterizes each figure into an in-memory PNG buffer (`BytesIO` at `panel_dpi`),
   and immediately closes both source figures inside a `try/finally` block so
   batch runs keep RSS bounded and never duplicate subplot/colorbar layout code.
3. Mounts both rendered panels into a `1 × 2` comparison figure, stamps combined
   provenance (`raw` + `transformed` snapshots), concatenates both summary
   DataFrames with a leading `profile_stage` column, and supports both inline JupyterLab
   rendering and paired PNG+CSV export (`export=True` or CLI
   `python -m src.scripts.eda.profile.overview`).

## Limits

- Plots 08–11 reflect the exact bin edges and quantiles emitted by
  `profile_stage.py`. Custom bin widths or bivariate scatterplots belong in
  `src/scripts/eda/{univariate,bivariate}/`, not `eda/profile/`.
- `local_illicit_db_overview.csv` carries `TABLESAMPLE` estimates for null cell
  counts on large tables; Plot 02 therefore relies exclusively on exact Parquet
  column scans (`local_{illicit,licit,transform}_columns.csv`).
- Side-by-side overview panels are rasterized at `panel_dpi` (default `160`) to
  preserve multi-panel layouts and colorbars without re-implementing every plot's
  axes geometry; vector editing of individual panels still uses the stage outputs
  in `raw/` and `transformed/`.

## Verification

```bash
python -m unittest src.scripts.eda.profile.tests.test_eda_profile
python -m src.scripts.eda.profile.main --stage raw
python -m src.scripts.eda.profile.overview
```
