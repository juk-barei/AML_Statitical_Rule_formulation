# Step 3 — Explore: boxplots and means
<!-- Last updated: 2026-11-29 | Edit count: 3 -->

- **Status:** done (all Lecture 02 EDA modules, outputs, and unified 4-arm `src/notebooks/1_EDA.ipynb` verified over frozen `phase1_transformed_transform_20261127T224625Z` via DuckDB)
- **Blocked by:** —
- **Blocks:** [Step 4](../04_assumptions/main.md)
- **Updated:** 2026-11-29

## Objective

Explore each response by canonical 4-arm cohort (`illicit`, `suspicious`, `licit`, `unlabeled`) following Lecture 02. Report centre, spread, shape, outliers, nested `suspicious` hops, sensitivities, and n-flow before formal testing.

## Resources / context

- `docs/external_resources/Lecture_02_Exploratory Data Analysis_v1.pdf`
- `src/notebooks/1_EDA.ipynb` — unified 4-arm Lecture 02 notebook (18/18 code cells verified)
- `docs/context/eda_structure.md` & `docs/context/multivariate_preview.md`
- `outputs/etl/load/phase1_transformed_transform_20261127T224625Z/` — frozen transformed Parquet snapshot

## Files

| Action | Path | Purpose |
| --- | --- | --- |
| create | `src/scripts/eda/{_shared,univariate,bivariate,multivariate,additional}/` + `profile/overview.py` | reusable DuckDB-backed EDA modules + tests |
| create | `src/notebooks/1_EDA.ipynb` | directory-mirrored unified 4-arm Lecture 02 notebook |
| create | `outputs/eda/{profile/compare/overview,univariate,bivariate,multivariate,additional}/` | paired PNG+CSV artifacts + `manifest.json` |

## Hypothesis trackers

| Hypothesis | Tracker | Status | Focus |
| --- | --- | --- | --- |
| H2 | [`H2.md`](../H2.md) | in_progress (EDA done; Step 4 next) | lifetime + burst (`elig_h2_ge5` vs. `any`) |
| H4 | [`H4.md`](../H4.md) | in_progress (EDA done; Step 4 next) | Jaccard + zero mass + no-dust TRX sensitivity |
| H6 | [`H6.md`](../H6.md) | in_progress (EDA done; Step 4 next) | CV (`all` + `out`) + inverted direction |

`H1`, `H3`, `H5` are deferred and have no tracker; see [`../DEFERRED.md`](../DEFERRED.md).

## Shared tasks

| File | Status | Blocked by | Output |
| --- | --- | --- | --- |
| [`../../_archive/hypothesis_testing/03_explore/01_eda_restructure_lecture02.md`](../../_archive/hypothesis_testing/03_explore/01_eda_restructure_lecture02.md) | done | — | `docs/context/eda_structure.md` + `src/notebooks/1_EDA.ipynb` |
| [`../../_archive/hypothesis_testing/03_explore/02_univariate_numerical.md`](../../_archive/hypothesis_testing/03_explore/02_univariate_numerical.md) | done | — | `outputs/eda/univariate/01..03*.{png,csv}` |
| [`../../_archive/hypothesis_testing/03_explore/03_univariate_categorical.md`](../../_archive/hypothesis_testing/03_explore/03_univariate_categorical.md) | done | — | `outputs/eda/univariate/04_*.{png,csv}` |
| [`../../_archive/hypothesis_testing/03_explore/04_bivariate_num_num.md`](../../_archive/hypothesis_testing/03_explore/04_bivariate_num_num.md) | done | — | `outputs/eda/bivariate/01_*.{png,csv}` |
| [`../../_archive/hypothesis_testing/03_explore/05_bivariate_num_cat.md`](../../_archive/hypothesis_testing/03_explore/05_bivariate_num_cat.md) | done | — | `outputs/eda/bivariate/02..03*.{png,csv}` |
| [`../../_archive/hypothesis_testing/03_explore/06_bivariate_cat_cat.md`](../../_archive/hypothesis_testing/03_explore/06_bivariate_cat_cat.md) | done | — | `outputs/eda/bivariate/04_*.{png,csv}` |
| [`../../_archive/hypothesis_testing/03_explore/07_multivariate_preview.md`](../../_archive/hypothesis_testing/03_explore/07_multivariate_preview.md) | done | — | `outputs/eda/multivariate/01..02*.{png,csv}` + `docs/context/multivariate_preview.md` |
| [`../../_archive/hypothesis_testing/03_explore/08_nflow_tables.md`](../../_archive/hypothesis_testing/03_explore/08_nflow_tables.md) | done | — | `outputs/eda/additional/04_phase1_nflow_reconciliation.{png,csv}` |
