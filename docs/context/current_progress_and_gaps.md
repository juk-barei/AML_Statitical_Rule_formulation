# Current progress vs the 8-step ANOVA workflow
<!-- Last updated: 2026-12-03 | Edit count: 7 -->

Status: **completed** / **in progress** / **not started**.
Frozen dataset: `phase1_transformed_transform_20261127T224625Z` (`9,876,867` wallets; `17,046` illicit, `3,959,525` suspicious, `5,180,495` licit, `719,801` unlabeled).
Matched cohort (`after_resampling/shared/`): `91,667` wallets (`17,046` illicit 100% census, `17,046` 2D-CEM licit controls across `activity_band × has_usdt`, `57,575` suspicious across `500 / 15,598` whole seeds with `max_cluster_size = 10,000`).

| Step | Status | Evidence / gap |
| --- | --- | --- |
| 1. Response, factor, groups | **Completed** | L1–L3 ETL, frozen 4-arm `cohort_wallet.parquet` + `wallet_features.parquet`, post-transform profiling, and `outputs/eda/profile/{transformed,compare,compare/overview}/` complete. |
| 2. H0, Ha, α | **Completed** | `docs/context/test_plan.md` finalized for clean `H0_L`/`Ha_L` (`illicit` vs. `licit`), `α = 0.05`, and Holm families. |
| 3. Explore boxplots/means | **Completed** | All Lecture 02 modules (`src/scripts/eda/{_shared,profile,univariate,bivariate,multivariate,additional}/`), `outputs/eda/`, and `src/notebooks/1_EDA.ipynb` verified. |
| 4. Assumptions | **Completed** | `docs/context/assumptions.md` + `outputs/hypothesis_testing/{before_resampling,after_resampling}/{h2,h4,h6}/{assumptions_*.{png,csv},seed_dependence.csv}` (seed-cluster ICC, Shapiro–Wilk, Anderson–Darling, Brown–Forsythe). |
| 5. F-test / Welch / KW | **Completed** | `outputs/hypothesis_testing/{before_resampling,after_resampling}/{h2,h4,h6}/{omnibus.csv,proportions.csv}` via pluggable `Sampler` (`capped` vs. `matched`). |
| 6. Post-hoc Games–Howell / Dunn | **Completed** | `outputs/hypothesis_testing/{before_resampling,after_resampling}/{h2,h6}/posthoc.csv` (Games–Howell + Dunn + Holm adjustment). |
| 7. Effect size η² / ω² / Cliff's δ | **Completed** | `outputs/hypothesis_testing/{before_resampling,after_resampling}/{h2,h4,h6}/{effects*.csv,activity_stratified.csv}` (2D matching resolves Simpson's Paradox on continuous `H2` lifetime `δ = +0.466 → -0.239` and `H6` CV `δ_out = -0.280`). |
| 8. Conclusion in context | **Completed** | `outputs/hypothesis_testing/{before_resampling,after_resampling}/{h2,h4,h6}/verdict.md`, `docs/context/final_report.md`, and `src/notebooks/before_resampling/2_HYPOTHESIS_TESTING_H_2_4_6.ipynb` verified (`S2`, `S4`, `S6` binary thresholds all `contradict` as written; continuous directional separation after 2D matching documented). |
| 9. Downstream modeling (`statistical_learning/`) & `main.py` | **Completed** | Phase-1 `RuleBasedScorer` (strictly `H2`/`H4`/`H6`, NULL-safe `cv_delta_t_all`) and Phase-2 `WeightedLogisticRegression` + depth-3 `WeightedGBDT` with DuckDB `first_tx_ts` temporal-split fallback, wired end-to-end in `main.py` (including ETL schema flags and `run_resampling_pipeline` before `after_resampling`). |
