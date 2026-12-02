# `statistical_learning`

Two-track modeling and rule-formulation pipeline downstream of `after_resampling` hypothesis testing (`outputs/hypothesis_testing/after_resampling/{h2,h4,h6}/`).

## Directory Structure

| Subdirectory | Phase / Role | Outputs (`outputs/statistical_learning/`) |
| --- | --- | --- |
| `shared/` | Frozen Parquet loader, seed-grouped 2D-stratified CV splitter, train-fold-only `FoldPreprocessor`, calibration & PR/FPR metrics | `shared/` |
| `rule_based/` | **Phase 1:** Activity-stratified & hurdle rules, train-fold-calibrated weighted score $R(w) = \sum w_i S_i$ for O(1) SQL/backend triage | `rule_based/{capped,full}/` |
| `ml/` | **Phase 2:** Tier-1 Linear+Interaction GLM (`WeightedLogisticRegression`) and Tier-2 non-linear benchmark (GBDT) | `ml/{capped,full}/` |

## Rules

- Read frozen Parquet from `outputs/etl/load/<snapshot>/` via DuckDB (`wallet_features.parquet`), never the live PostgreSQL mirror and never `matched_cohort.parquet` as a single CV pool.
- Group CV splits by `COALESCE(primary_seed_address, wallet_address)` so no laundering cluster spans train and validation.
- Keep `illicit`, `licit`, `suspicious`, and `unlabeled` separate; train/evaluate binary models on `illicit` vs. `licit` (`1:304` true prior), and audit `suspicious` / `unlabeled` out-of-sample.
- Fit all stateful preprocessing (Winsorization, imputation, scaling, rule weights/thresholds) strictly inside training folds (weighted when `mode="capped"`).

Architecture, math audit, and roadmap: [`docs/dev/statistical_learning/architecture-and-model-plan.md`](../../../docs/dev/statistical_learning/architecture-and-model-plan.md).
Data and inference contract: [`AGENTS.md`](../../../AGENTS.md).
