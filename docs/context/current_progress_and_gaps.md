# Current progress vs the 8-step ANOVA workflow
<!-- Last updated: 2026-11-30 | Edit count: 5 -->

Status: **completed** / **in progress** / **not started**.
Frozen dataset: `phase1_transformed_transform_20261127T224625Z` (`9,876,867` wallets; `17,046` illicit, `3,959,525` suspicious, `5,180,495` licit, `719,801` unlabeled).

| Step | Status | Evidence / gap |
| --- | --- | --- |
| 1. Response, factor, groups | **Completed** | L1–L3 ETL, frozen 4-arm `cohort_wallet.parquet` + `wallet_features.parquet`, post-transform profiling, and `outputs/eda/profile/{transformed,compare,compare/overview}/` complete. |
| 2. H0, Ha, α | **Completed** | `docs/context/test_plan.md` finalized for clean `H0_L`/`Ha_L` (`illicit` vs. `licit`), `α = 0.05`, and Holm families. |
| 3. Explore boxplots/means | **Completed** | All Lecture 02 modules (`src/scripts/eda/{_shared,profile,univariate,bivariate,multivariate,additional}/`), `outputs/eda/`, and `src/notebooks/1_EDA.ipynb` verified. |
| 4. Assumptions | **Completed** | `docs/context/assumptions.md` + `outputs/hypothesis_testing/before_resampling/{h2,h4,h6}/{assumptions_*.{png,csv},seed_dependence.csv}` (seed-cluster ICC, Shapiro–Wilk, Anderson–Darling, Brown–Forsythe). |
| 5. F-test / Welch / KW | **Completed** | `outputs/hypothesis_testing/before_resampling/{h2,h4,h6}/{omnibus.csv,proportions.csv}` (Welch primary, KW sensitivity, Fisher/Wilson binary contrasts, seed-cluster bootstrap). |
| 6. Post-hoc Games–Howell / Dunn | **Completed** | `outputs/hypothesis_testing/before_resampling/{h2,h6}/posthoc.csv` (Games–Howell + Dunn + Holm adjustment). |
| 7. Effect size η² / ω² / Cliff's δ | **Completed** | `outputs/hypothesis_testing/before_resampling/{h2,h4,h6}/{effects*.csv,activity_stratified.csv}` ($\eta^2$, $\omega^2$, Cliff's $\delta$, Welch $d$, seed-cluster bootstrap CIs). |
| 8. Conclusion in context | **Completed** | `outputs/hypothesis_testing/before_resampling/{h2,h4,h6}/verdict.md`, `docs/context/final_report.md`, and `src/notebooks/before_resampling/2_HYPOTHESIS_TESTING.ipynb` verified (`H2`, `H4`, `H6` all `contradict` as written; concrete redesigns documented). `after_resampling/` mirrors the same skeleton (populated as resampled runs land). |
