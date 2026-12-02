# Statistical learning — implementation plan
<!-- Created: 2026-12-02 | Last updated: 2026-12-02 | Edit count: 1 -->

- **Objective:** Build leakage-free, seed-grouped statistical learning pipelines (`split/`, `features/`, `models/`, `calibration/`) over the frozen Parquet snapshot `phase1_transformed_transform_20261127T224625Z`, grounded in `after_resampling` empirical findings.
- **Blueprint:** [`docs/dev/statistical_learning/architecture-and-model-plan.md`](../../docs/dev/statistical_learning/architecture-and-model-plan.md)

## Tasks

| Phase / ID | Subcategory | Branch | Status | Blocked by | Blocks | Produces |
| --- | --- | --- | --- | --- | --- | --- |
| `01_architecture_plan` | `general` | `layhok/STL-general` | `done` | `after_resampling` H2/H4/H6 verdicts | `02_seed_grouped_split` | `architecture-and-model-plan.md`, `tasks/statistical_learning/main.md` |
| `02_seed_grouped_split` | `split` | `layhok/STL-split` | `todo` | `01_architecture_plan` | `03_stateful_features`, `04_tier1_tier2_models` | `src/scripts/statistical_learning/split/` (`StratifiedGroupKFold` + zero-seed-overlap tests) + `scikit-learn` in `pyproject.toml` |
| `03_stateful_features` | `features` | `layhok/STL-features` | `todo` | `02_seed_grouped_split` | `04_tier1_tier2_models` | `src/scripts/statistical_learning/features/` (train-fold `QuantileWinsorizer`, `RobustScaler`, `P(J>0)` hurdle, `activity_band` interactions + leakage tests) |
| `04_tier1_tier2_models` | `models` | `layhok/STL-models` | `todo` | `03_stateful_features` | `05_calibration_and_weights` | `src/scripts/statistical_learning/models/` (Tier-1 ElasticNet LogReg + Tier-2 GBDT + `outputs/statistical_learning/` PR-AUC & stratified metrics) |
| `05_calibration_and_weights` | `calibration` | `layhok/STL-calibration` | `blocked` | `04_tier1_tier2_models`; finalized redesigned H2/H4/H6 & H1/H3/H5 verdicts | Web-app Phase-2 risk score `R(A)` | `src/scripts/statistical_learning/calibration/` (OOF Platt/Isotonic calibration, prior-odds offset, `w_1..w_6` & cutoff export) |

Status vocabulary: `todo` / `in_progress` / `blocked` / `done` (per [`AGENTS.md`](../../AGENTS.md)).
